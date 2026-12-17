from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import uuid
from typing import Any

from app.capabilities.results import TableCommandResultV2
from app.developer.auth import CustomerIdentity, identifier
from app.developer.errors import DeveloperError
from app.developer.locking import integration_lock
from app.developer.operations import MAX_PAYLOAD_BYTES, validate_operations
from app.services.change_set_store_v2 import get_change_set_store_v2
from app.services.collaboration_store_v2 import get_collaboration_store_v2
from app.services.table_store_provider_v2 import get_table_store_v2
from app.services.workspace_service_v2 import get_workspace_store_v2


def fingerprint(value: Any) -> str:
    try:
        encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise DeveloperError("invalid_input", "Values must be finite JSON data.") from exc
    return "sha256:" + hashlib.sha256(encoded.encode()).hexdigest()


def result_or_error(result: TableCommandResultV2) -> TableCommandResultV2:
    if result.ok:
        return result
    error = result.error or {}
    code = str(error.get("type") or "invalid_input")
    status = int(error.get("statusCode") or (404 if code == "not_found" else
        403 if code == "permission_denied" else 409 if code in {
            "approval_required", "invalid_change_set_state", "change_set_id_reused", "conflict",
            "precondition_failed", "nothing_to_undo", "nothing_to_redo", "history_conflict"} else 422))
    raise DeveloperError(code, str(error.get("message") or result.content or "Request failed."), status=status,
        details={"currentVersion": result.current_version} if result.current_version is not None else None)


def ensure_identity_workspace(identity: CustomerIdentity) -> None:
    """Map customer grants to engine ACLs inside a verified tenant namespace.

    The registry owner is a deterministic infrastructure principal. Customer
    subjects remain separate actors, and every request still checks its token's
    scopes and table allowlist even if a previous session had broader grants.
    """
    registry = get_workspace_store_v2()
    workspace = registry.ensure_workspace(workspace_id=identity.internal_workspace_id,
        owner_user_id=identity.workspace_owner_id, name=identity.workspace_id)
    if workspace.get("ownerUserId") != identity.workspace_owner_id:
        raise DeveloperError("permission_denied", "Workspace belongs to another authority.", status=403)
    collaboration = get_collaboration_store_v2()
    role = "editor" if identity.scopes.intersection({"table:create", "change_set:write", "change_set:review", "change_set:commit"}) else "viewer"
    member = collaboration.get_member(identity.internal_workspace_id, identity.actor_id)
    if member is None:
        collaboration.ensure_owner_member(identity.internal_workspace_id, identity.actor_id)
        collaboration.update_member_role(identity.internal_workspace_id, identity.actor_id, role)
    elif member.get("role") != role and member.get("status") == "active":
        collaboration.update_member_role(identity.internal_workspace_id, identity.actor_id, role)
    elif member.get("status") != "active":
        raise DeveloperError("permission_denied", "Workspace access has been revoked.", status=403)


@contextmanager
def session(identity: CustomerIdentity):
    with integration_lock(identity.internal_workspace_id):
        ensure_identity_workspace(identity)
        yield identity.gateway()


def table_state(identity: CustomerIdentity, table_id: str) -> dict[str, Any]:
    identity.authorize_table(table_id)
    state = get_table_store_v2().get_table_metadata(identity.internal_table_id(table_id))
    if state is None:
        raise DeveloperError("not_found", "Table not found.", status=404)
    source = state.get("source") or {}
    authority = source.get("developerAuthority") or {}
    if (source.get("workspaceId") != identity.internal_workspace_id or authority != {
        "issuer": identity.issuer, "tenantId": identity.tenant_id,
        "workspaceId": identity.workspace_id, "tableId": table_id}):
        raise DeveloperError("permission_denied", "Table belongs to another authority.", status=403)
    return state


def public_read(data: dict[str, Any], identity: CustomerIdentity, table_id: str) -> dict[str, Any]:
    return {**data, "tableId": table_id, "workspaceId": identity.workspace_id}


def normalize_filter(value, *, depth: int = 0):
    if depth > 8:
        raise DeveloperError("invalid_input", "Filter nesting exceeds 8 levels.")
    if value is None:
        return None
    if isinstance(value, list):
        return {"op": "and", "items": [normalize_filter(item, depth=depth + 1) for item in value]} if value else None
    if not isinstance(value, dict):
        raise DeveloperError("invalid_input", "Filter entries must be objects.")
    op = value.get("op")
    if op is not None and not isinstance(op, str):
        raise DeveloperError("invalid_input", "Filter op must be a string.")
    if op in {"and", "or"}:
        items = value.get("items")
        if not isinstance(items, list):
            raise DeveloperError("invalid_input", "Logical filters require an items array.")
        return {"op": op, "items": [normalize_filter(item, depth=depth + 1) for item in items]}
    if op == "not":
        return {"op": "not", "item": normalize_filter(value.get("item"), depth=depth + 1)}
    operator = value.get("operator") or op
    if not isinstance(operator, str):
        raise DeveloperError("invalid_input", "A filter requires a supported string operator.")
    operator = {"ne": "neq", "isNull": "is_null", "isNotNull": "not_null", "startsWith": "starts_with", "endsWith": "ends_with"}.get(operator, operator)
    return {"column": value.get("columnKey") or value.get("column"), "operator": operator, "value": value.get("value")}


def descriptor(identity: CustomerIdentity, gateway, table_id: str) -> dict[str, Any]:
    table_state(identity, table_id)
    data = gateway.tables.describe_table(identity.internal_table_id(table_id))
    can_write = "change_set:write" in identity.scopes
    can_user_commit = identity.actor_type == "user" and "change_set:commit" in identity.scopes
    data["capabilities"] = {"canRead": "table:read" in identity.scopes,
        "canCreateChangeSet": can_write, "canReviewChangeSet": identity.actor_type == "user" and "change_set:review" in identity.scopes,
        "canCommitChangeSet": can_user_commit, "canReadHistory": "table:read" in identity.scopes,
        "canUndo": can_write, "canRedo": can_write, "canFormat": can_write,
        "canChangeStructure": can_write, "canDirectWrite": False}
    for column in data["columns"]:
        column["writable"] = bool(column.get("writable") and can_write and column.get("type") != "formula")
    return public_read(data, identity, table_id)


def table_snapshot(identity: CustomerIdentity, gateway, table_id: str) -> dict[str, Any]:
    identity.authorize("table:read")
    table_state(identity, table_id)
    raw = get_table_store_v2().get_table(identity.internal_table_id(table_id)) or {}
    if len(raw.get("columns", [])) > 50 or len(raw.get("rows", [])) > 10000:
        raise DeveloperError("budget_exceeded", "Snapshot exceeds 50 columns or 10000 rows.")
    result = result_or_error(gateway.tables.get_table(identity.internal_table_id(table_id)))
    table = result.table or {}
    if len(table.get("columns", [])) > 50 or len(table.get("rows", [])) > 10000:
        raise DeveloperError("budget_exceeded", "Snapshot exceeds 50 columns or 10000 rows.")
    data = {"tableId": table_id, "workspaceId": identity.workspace_id,
        "snapshotVersion": result.current_version, "table": table}
    try:
        encoded = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise DeveloperError("invalid_input", "Snapshot contains unsupported data.") from exc
    if len(encoded) > MAX_PAYLOAD_BYTES:
        raise DeveloperError("budget_exceeded", "Snapshot exceeds the 8 MiB response limit.")
    return data


def validate_initial_table(table: dict[str, Any]) -> None:
    if not isinstance(table.get("columns"), list) or not table["columns"] or not isinstance(table.get("rows"), list):
        raise DeveloperError("invalid_input", "table requires non-empty columns and a rows array.")
    if len(table["columns"]) > 50 or len(table["rows"]) > 10000:
        raise DeveloperError("budget_exceeded", "Initial table exceeds 50 columns or 10000 rows.")
    keys, ids = set(), set()
    for column in table["columns"]:
        if not isinstance(column, dict) or not isinstance(column.get("key"), str) or not column["key"]:
            raise DeveloperError("invalid_input", "Each column requires a key.")
        if column["key"] in keys or not isinstance(column.get("id"), str) or column["id"] in ids:
            raise DeveloperError("invalid_input", "Column keys and IDs must be unique.")
        keys.add(column["key"])
        ids.add(column["id"])
    row_ids = set()
    for row in table["rows"]:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"] or ":" in row["id"] or row["id"] in row_ids or not isinstance(row.get("cells"), dict):
            raise DeveloperError("invalid_input", "Rows require unique IDs and cells objects.")
        if any(key not in keys for key in row["cells"]):
            raise DeveloperError("invalid_input", "Row cells reference unknown columns.")
        row_ids.add(row["id"])
    if type(table.get("version", 1)) is not int or table.get("version", 1) != 1:
        raise DeveloperError("invalid_input", "A new table must start at version 1.")
    fingerprint(table)
    from app.table_engine import validate_table_dict
    valid, message = validate_table_dict(table)
    if not valid:
        raise DeveloperError("invalid_input", message)


def create_table(identity: CustomerIdentity, gateway, body) -> dict[str, Any]:
    identity.authorize("table:create")
    identity.authorize("table:read")
    if body.workspaceId is not None and body.workspaceId != identity.workspace_id:
        raise DeveloperError("permission_denied", "workspaceId must match the signed session.", status=403)
    table_id = body.tableId or "table_" + uuid.uuid4().hex
    identity.authorize_table(table_id)
    internal_id = identity.internal_table_id(table_id)
    if get_table_store_v2().get_table_metadata(internal_id) is not None:
        raise DeveloperError("already_exists", "Table ID already exists; bootstrap cannot overwrite data.", status=409)
    table = deepcopy(body.table)
    if not isinstance(table.get("columns"), list) or not isinstance(table.get("rows"), list):
        raise DeveloperError("invalid_input", "table requires columns and rows arrays.")
    for column in table["columns"]:
        if isinstance(column, dict) and column.get("id") is None:
            column["id"] = identifier("dev_col_", str(column.get("key") or ""))
    table.setdefault("version", 1)
    table.setdefault("columnOrder", [item.get("id") for item in table.get("columns", []) if isinstance(item, dict)])
    table.setdefault("meta", {"version": "tablespec.v2", "name": table_id, "locale": "en-US"})
    validate_initial_table(table)
    result_or_error(gateway.tables.bootstrap(table_id=internal_id, table=table,
        source_metadata={"developerAuthority": {"issuer": identity.issuer,
            "tenantId": identity.tenant_id, "workspaceId": identity.workspace_id, "tableId": table_id}}))
    return descriptor(identity, gateway, table_id)


def idempotency_key(value: str | None) -> str:
    if not value or not value.strip() or len(value) > 200:
        raise DeveloperError("invalid_input", "Idempotency-Key header is required (1 to 200 characters).")
    return value.strip()


def proposal_id(identity: CustomerIdentity, table_id: str, key: str, action: str) -> str:
    return identifier("dev_cs_", identity.internal_table_id(table_id), identity.actor_id, action, key)


def proposal_digest(change: dict[str, Any]) -> str:
    # Only immutable content; approvals, retries, and leases do not change it.
    return fingerprint({key: change.get(key) for key in (
        "changeSetId", "tableId", "baseVersion", "ops", "userIntent", "preview", "preconditions", "changeType")})


def normalize_proposal(change: dict[str, Any], table_id: str) -> dict[str, Any]:
    preview = deepcopy(change.get("preview"))
    if isinstance(preview, dict):
        preview["tableId"] = table_id
        preview.pop("transaction", None)
        preview.pop("appliedTx", None)
        for key in ("resultSummary", "resultWindow"):
            if isinstance(preview.get(key), dict):
                preview[key]["tableId"] = table_id
    return {"changeSetId": change["changeSetId"], "tableId": table_id,
        "baseVersion": change.get("baseVersion"), "revision": 1,
        "contentDigest": proposal_digest(change), "status": change["status"],
        "approvalState": change.get("approvalState"), "preview": preview,
        "createdAt": change.get("createdAt"), "updatedAt": change.get("updatedAt"),
        "riskLevel": change.get("riskLevel"), "warnings": change.get("warnings", [])}


def load_proposal(identity: CustomerIdentity, gateway, change_set_id: str) -> tuple[dict[str, Any], str]:
    # Read only the minimal routing reference until its trusted namespace is checked.
    change = get_change_set_store_v2().get(change_set_id)
    if change is None:
        raise DeveloperError("not_found", "ChangeSet not found.", status=404)
    metadata = change.get("meta") or {}
    table_id = str(metadata.get("developerTableId") or "")
    table_state(identity, table_id)
    if change.get("tableId") != identity.internal_table_id(table_id):
        raise DeveloperError("permission_denied", "ChangeSet belongs to another authority.", status=403)
    # The public read route checks read scope; write routes have their own narrow
    # scope and obtain application ACL validation in the actual capability call.
    return change, table_id


def check_binding(change: dict[str, Any], body) -> None:
    if body.revision != 1 or body.contentDigest != proposal_digest(change):
        raise DeveloperError("proposal_changed", "Proposal revision or digest no longer matches the reviewed content.", status=409)


def check_version(state: dict[str, Any], base_version: int) -> None:
    current = int(state.get("version") or 0)
    if base_version != current:
        raise DeveloperError("version_conflict", "Table changed; refresh and create a new proposal.", status=409,
            details={"baseVersion": base_version, "currentVersion": current})


def _persist_stable_preview(change: dict[str, Any]) -> dict[str, Any]:
    # Full immutable preview is in the durable ChangeSet. The legacy registry is
    # process-local; developer revision+digest replaces that temporary binding.
    change["sourcePreviewId"] = None
    change["previewRef"] = None
    return get_change_set_store_v2().save(change)


def create_proposal(identity: CustomerIdentity, gateway, table_id: str, body, key: str) -> dict[str, Any]:
    identity.authorize("change_set:write")
    state = table_state(identity, table_id)
    cs_id = proposal_id(identity, table_id, key, "create")
    # Preserve request fingerprints generated before the operations extension.
    request_digest = fingerprint(body.model_dump(exclude={"operations"} if body.operations is None else {"changes"}))
    existing = get_change_set_store_v2().get(cs_id)
    if existing is not None:
        if (existing.get("meta") or {}).get("developerRequestFingerprint") != request_digest:
            raise DeveloperError("idempotency_conflict", "Idempotency-Key was already used with a different request.", status=409)
        return normalize_proposal(existing, table_id)
    check_version(state, body.baseVersion)
    table = get_table_store_v2().get_table(identity.internal_table_id(table_id)) or {}
    ops = deepcopy(body.operations) if body.operations is not None else [
        {"op": "update_cell", "target": {"by": "id", "value": change.rowId},
            "column_key": change.columnKey, "value": change.value} for change in body.changes or []]
    for index, op in enumerate(ops):
        if op.get("op") == "add_row" and "row_id" not in op:
            op["row_id"] = identifier("dev_row_", cs_id, str(index))
    ops = validate_operations(ops, table)
    result = result_or_error(gateway.change_sets.create(identity.internal_table_id(table_id), ops=ops,
        user_intent=body.userIntent, base_version=body.baseVersion, approval_mode="manual",
        change_set_id=cs_id, tx_id=identifier("dev_tx_", cs_id),
        meta={"source": "agent" if identity.actor_type == "agent" else "human", "actor_type": identity.actor_type,
            "developerTableId": table_id, "developerRequestFingerprint": request_digest,
            "developerSubject": identity.subject, "developerDelegatedBy": identity.delegated_by}))
    return normalize_proposal(_persist_stable_preview(result.extra["changeSet"]), table_id)


def undo_proposal(identity: CustomerIdentity, gateway, table_id: str, body, key: str) -> dict[str, Any]:
    return history_proposal(identity, gateway, table_id, body, key, action="undo")


def redo_proposal(identity: CustomerIdentity, gateway, table_id: str, body, key: str) -> dict[str, Any]:
    return history_proposal(identity, gateway, table_id, body, key, action="redo")


def history_proposal(identity: CustomerIdentity, gateway, table_id: str, body, key: str, *, action: str) -> dict[str, Any]:
    identity.authorize("change_set:write")
    state = table_state(identity, table_id)
    if body.targetTransactionId and body.transactionId and body.targetTransactionId != body.transactionId:
        raise DeveloperError("invalid_input", "Conflicting transaction targets.")
    target = body.targetTransactionId or body.transactionId
    cs_id = proposal_id(identity, table_id, key, action)
    request_digest = fingerprint(body.model_dump())
    existing = get_change_set_store_v2().get(cs_id)
    if existing is not None:
        if (existing.get("meta") or {}).get("developerRequestFingerprint") != request_digest:
            raise DeveloperError("idempotency_conflict", f"Idempotency-Key was already used with a different {action} request.", status=409)
        return normalize_proposal(existing, table_id)
    if body.baseVersion is not None:
        check_version(state, body.baseVersion)
    create = gateway.change_sets.create_undo if action == "undo" else gateway.change_sets.create_redo
    result = result_or_error(create(identity.internal_table_id(table_id), approval_mode="manual",
        change_set_id=cs_id, tx_id=identifier("dev_tx_", cs_id), target_transaction_id=target,
        meta={"source": "agent" if identity.actor_type == "agent" else "human", "actor_type": identity.actor_type,
            "developerTableId": table_id, "developerRequestFingerprint": request_digest,
            "developerSubject": identity.subject, "developerDelegatedBy": identity.delegated_by}))
    return normalize_proposal(_persist_stable_preview(result.extra["changeSet"]), table_id)


def review_proposal(identity: CustomerIdentity, gateway, change: dict[str, Any], table_id: str, body) -> dict[str, Any]:
    identity.authorize("change_set:review")
    check_binding(change, body)
    check_version(table_state(identity, table_id), int(change["baseVersion"]))
    result = result_or_error(gateway.change_sets.review(change["changeSetId"], action=body.decision,
        reason=body.reason, reviewer_id=identity.actor_id, reviewer_type="user"))
    saved = result.extra["changeSet"]
    saved["developerApproval"] = {"revision": body.revision, "contentDigest": body.contentDigest,
        "actorId": identity.actor_id, "subject": identity.subject, "decision": body.decision}
    get_change_set_store_v2().save(saved)
    return normalize_proposal(saved, table_id)


def commit_receipt(change: dict[str, Any], table_id: str) -> dict[str, Any]:
    return {"tableId": table_id, "changeSetId": change["changeSetId"],
        "transactionId": change["committedTxId"], "version": change["currentVersion"],
        "committedAt": change["committedAt"]}


def recover_committed(change: dict[str, Any]) -> dict[str, Any]:
    if change.get("status") == "committed":
        return change
    tx_id = identifier("dev_tx_", change["changeSetId"])
    for tx in get_table_store_v2().get_history(change["tableId"]):
        if tx.get("id") == tx_id and (tx.get("meta") or {}).get("change_set_id") == change["changeSetId"]:
            change.update({"status": "committed", "committedTxId": tx_id, "appliedTx": tx,
                "currentVersion": int((tx.get("original_tx") or {}).get("base_version") or change["baseVersion"]) + 1,
                "committedAt": change.get("developerCommitStartedAt") or datetime.now(timezone.utc).isoformat()})
            get_change_set_store_v2().save(change)
            return change
    return change


def commit_proposal(identity: CustomerIdentity, gateway, change: dict[str, Any], table_id: str, body, key: str) -> dict[str, Any]:
    identity.authorize("change_set:commit")
    check_binding(change, body)
    approval = change.get("developerApproval") or {}
    if approval.get("decision") != "approve" or approval.get("revision") != body.revision or approval.get("contentDigest") != body.contentDigest:
        raise DeveloperError("approval_required", "A user must approve this exact proposal revision and digest.", status=409)
    commit_identity = {"actorId": identity.actor_id, "key": key}
    previous = change.get("developerCommitIdentity")
    if previous is not None and previous != commit_identity:
        raise DeveloperError("idempotency_conflict", "This proposal already has another commit request.", status=409)
    changes = get_change_set_store_v2()
    offset = 0
    while True:
        batch = changes.list_for_table(change["tableId"], limit=200, offset=offset)
        if any(other.get("changeSetId") != change["changeSetId"] and other.get("developerCommitIdentity") == commit_identity for other in batch):
            raise DeveloperError("idempotency_conflict", "Commit Idempotency-Key belongs to another proposal.", status=409)
        if len(batch) < 200:
            break
        offset += len(batch)
    change = recover_committed(change)
    if change.get("status") == "committed":
        return commit_receipt(change, table_id)
    state = table_state(identity, table_id)
    check_version(state, int(change["baseVersion"]))
    change["developerCommitIdentity"] = commit_identity
    change.setdefault("developerCommitStartedAt", datetime.now(timezone.utc).isoformat())
    collaboration = get_collaboration_store_v2()
    # Reuse the existing single-writer fencing mechanism for each commit. The
    # client need not manage leases, and concurrent users receive a conflict.
    lease = collaboration.acquire_lease(change["tableId"], identity.actor_id, 120)
    if lease.get("holderUserId") != identity.actor_id or lease.get("status") != "active":
        raise DeveloperError("edit_lease_held", "Another editor is committing this table.", status=409, retryable=True)
    change.setdefault("meta", {})["editLease"] = {"leaseId": lease["leaseId"], "fencingToken": lease["fencingToken"]}
    changes.save(change)
    try:
        result = result_or_error(gateway.change_sets.commit(change["changeSetId"], tx_id=identifier("dev_tx_", change["changeSetId"])))
        return commit_receipt(result.extra["changeSet"], table_id)
    finally:
        collaboration.release_lease(change["tableId"], identity.actor_id, lease["leaseId"], lease["fencingToken"])


def normalize_history(item: dict[str, Any]) -> dict[str, Any]:
    original = item.get("original_tx") or {}
    meta = item.get("meta") or {}
    change = get_change_set_store_v2().get(str(meta.get("change_set_id") or "")) or {}
    return {"transactionId": item.get("id"), "version": item.get("appliedVersion") or int(original.get("base_version") or 0) + 1,
        "committedAt": change.get("committedAt") or item.get("applied_at") or item.get("appliedAt"),
        "changeSetId": meta.get("change_set_id"), "actor": {"id": meta.get("user_id"), "type": meta.get("actor_type") or meta.get("source")},
        "summary": f"{len(original.get('ops') or [])} operation(s)",
        "undoOfTransactionId": meta.get("undo_of_transaction_id"),
        "redoOfTransactionId": meta.get("redo_of_transaction_id")}


def public_diff(change: dict[str, Any]) -> list[dict[str, Any]]:
    """Copy only review data, excluding transaction and authority metadata."""
    result = []
    before = (change.get("appliedTxPreview") or {}).get("before") or {}
    after = (change.get("appliedTxPreview") or {}).get("after") or {}
    for item in (change.get("preview") or {}).get("changes") or []:
        kind = item.get("type")
        normalized = {"rowId": item.get("rowId"), "columnKey": item.get("columnKey"),
            "before": deepcopy(item.get("beforeRaw", item.get("before"))),
            "after": deepcopy(item.get("afterRaw", item.get("after"))),
            "kind": "setCell" if kind == "cell" else kind}
        if kind != "cell":
            for key in ("columnId", "mergeId", "title", "beforeExists", "afterExists"):
                if key in item:
                    normalized[key] = deepcopy(item[key])
            if kind in {"row", "column"}:
                field, target = ("rows", item.get("rowId")) if kind == "row" else ("columns", item.get("columnId"))
                allowed = {"id", "cells", "format"} if kind == "row" else COLUMN_REVIEW_FIELDS
                for side, snapshots in (("before", before), ("after", after)):
                    value = (snapshots.get(field, {}).get(target) or {}).get("value")
                    normalized[side] = {key: deepcopy(value[key]) for key in allowed if key in value} if isinstance(value, dict) else None
                normalized["action"] = "add" if not item.get("beforeExists") else "delete" if not item.get("afterExists") else "update"
        result.append(normalized)
    return result


COLUMN_REVIEW_FIELDS = {"id", "key", "title", "type", "format", "required", "expr", "result_type", "resultType"}
