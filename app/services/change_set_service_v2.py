from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import logging
from typing import Any, Literal
import uuid

from app.capabilities.results import TableCommandResultV2
from app.services.change_set_store_v2 import (
    ChangeSetStoreV2,
    InMemoryChangeSetStoreV2,
    PostgresChangeSetStoreV2,
    SqliteChangeSetStoreV2,
    get_change_set_store_v2,
    reset_change_set_store_v2,
)
from app.services.preview_store_v2 import validate_preview_for_apply_v2
from app.services.context_pack_service_v2 import validate_context_pack_for_change_set_v2
from app.services.table_access_v2 import (
    require_table_read_access,
    require_table_write_access,
    resolve_table_role,
)
from app.services.table_command_service_v2 import execute_table_transaction_v2
from app.services.table_event_service_v2 import publish_change_set_event_v2
from app.services.table_store_provider_v2 import get_table_store_v2
from app.services.table_preview_service_v2 import preview_transaction_v2
from app.table_engine_v2 import AppliedTx
from app.services.human_history_v2 import history_candidates, history_meta, history_target_changed


ApprovalMode = Literal["manual", "auto_safe", "agent_auto", "agent_review", "agent_self_review"]

logger = logging.getLogger(__name__)

SUPPORTED_CHANGE_SET_OPS = frozenset(
    {
        "update_cell",
        "batch_update",
        "add_row",
        "delete_row",
        "move_row",
        "resize_row",
        "restore_row_order",
        "add_column",
        "delete_column",
        "move_column",
        "resize_column",
        "rename_column",
        "format_cells",
        "restore_cell_formats",
        "restore_column_order",
        "merge_cells",
        "unmerge_cells",
        "restore_merges",
    }
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _new_change_set_id() -> str:
    return "cs_" + uuid.uuid4().hex[:10]


def _semantic_meta(meta: dict[str, Any] | None) -> dict[str, Any]:
    return {
        str(key): deepcopy(value)
        for key, value in (meta or {}).items()
        if str(key) not in {"requestId", "request_id"}
    }


def _request_fingerprint(
    *,
    table_id: str,
    ops: list[dict[str, Any]],
    user_intent: str | None,
    approval_mode: ApprovalMode,
    tx_id: str | None,
    base_version: int | None,
    read_set: list[str] | None,
    preconditions: dict[str, Any] | None,
    meta: dict[str, Any] | None,
    preview_id: str | None,
    change_type: str,
    related_transaction_ids: list[str] | None,
    context_pack_ref: dict[str, Any] | None,
) -> str:
    payload = {
        "tableId": table_id,
        "ops": ops,
        "userIntent": user_intent or "",
        "approvalMode": approval_mode,
        "txId": tx_id,
        "baseVersion": base_version,
        "readSet": read_set or [],
        "preconditions": preconditions or {},
        "meta": _semantic_meta(meta),
        "previewId": preview_id,
        "changeType": change_type,
        "relatedTransactionIds": related_transaction_ids or [],
    }
    if context_pack_ref is not None:
        payload["contextPackRef"] = context_pack_ref
    raw = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _materialize_generated_ids(
    ops: list[dict[str, Any]],
    *,
    change_set_id: str,
) -> list[dict[str, Any]]:
    """Freeze generated row/column IDs so preview and commit address the same objects."""
    materialized = deepcopy(ops)
    for index, op in enumerate(materialized):
        op_name = str(op.get("op") or "")
        seed = f"{change_set_id}:{index}:{op_name}".encode("utf-8")
        suffix = hashlib.sha256(seed).hexdigest()[:12]
        if op_name == "add_row" and not op.get("row_id"):
            op["row_id"] = f"row_{suffix}"
        elif op_name == "add_column" and isinstance(op.get("column"), dict):
            column = op["column"]
            if not column.get("id"):
                column["id"] = f"col_{suffix}"
    return materialized


def _validate_ops(ops: list[dict[str, Any]]) -> TableCommandResultV2 | None:
    if not ops:
        return _make_error(
            "ops must contain at least one operation",
            error_type="invalid_tool_input",
            status_code=422,
        )
    for index, op in enumerate(ops):
        if not isinstance(op, dict):
            return _make_error(
                f"ops[{index}] must be an object",
                error_type="invalid_tool_input",
                status_code=422,
            )
        op_name = str(op.get("op") or "").strip()
        if op_name not in SUPPORTED_CHANGE_SET_OPS:
            return _make_error(
                f"ops[{index}].op is not supported: {op_name or '<empty>'}",
                error_type="invalid_tool_input",
                status_code=422,
            )
    return None


def _normalize_approval_mode(value: str | None) -> ApprovalMode:
    if value in {"manual", "auto_safe", "agent_auto", "agent_review", "agent_self_review"}:
        return value  # type: ignore[return-value]
    return "manual"


def _make_error(
    message: str,
    *,
    error_type: str = "error",
    status_code: int | None = None,
    change_set: dict[str, Any] | None = None,
) -> TableCommandResultV2:
    error: dict[str, Any] = {"type": error_type, "message": message}
    if status_code is not None:
        error["statusCode"] = status_code
    return TableCommandResultV2(
        ok=False,
        type="change_set",
        content=message,
        extra={"changeSet": change_set} if change_set is not None else None,
        error=error,
    )


def _operation_count(ops: list[dict[str, Any]]) -> int:
    total = 0
    for op in ops:
        if op.get("op") == "batch_update" and isinstance(op.get("updates"), list):
            total += len(op.get("updates") or [])
        else:
            total += 1
    return total


def _risk_for_ops(ops: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    warnings: list[dict[str, Any]] = []
    op_names = {str(op.get("op") or "") for op in ops}
    count = _operation_count(ops)

    high_ops = {"delete_row", "delete_column", "restore_row_order", "restore_column_order"}
    medium_ops = {"add_column", "move_row", "move_column", "batch_update"}

    risk = "low"
    if op_names & high_ops:
        risk = "high"
        warnings.append({
            "type": "high_risk_operation",
            "message": "ChangeSet contains structural delete or restore operations.",
        })
    elif count > 20:
        risk = "high"
        warnings.append({
            "type": "large_change",
            "message": "ChangeSet affects more than 20 operations.",
        })
    elif op_names & medium_ops or count > 3:
        risk = "medium"

    for op in ops:
        value = op.get("value")
        if isinstance(value, str) and value.startswith("=") and risk == "low":
            risk = "medium"
            warnings.append({
                "type": "formula_change",
                "message": "ChangeSet modifies formula-like cell content.",
            })
    return risk, warnings


def _approval_state_for_new_change_set(
    approval_mode: ApprovalMode,
    risk_level: str,
    warnings: list[dict[str, Any]],
) -> str:
    if approval_mode == "auto_safe":
        if risk_level == "low" and not warnings:
            return "auto_approved"
        return "rejected_by_policy"
    if approval_mode == "agent_auto":
        if risk_level in {"low", "medium"} and not warnings:
            return "auto_approved"
        return "awaiting_confirmation"
    if approval_mode == "agent_review":
        return "awaiting_agent_review"
    if approval_mode == "agent_self_review":
        if risk_level == "low" and not warnings:
            return "approved_by_agent"
        return "needs_human"
    return "awaiting_confirmation"


def _can_commit(change_set: dict[str, Any]) -> bool:
    return str(change_set.get("approvalState") or "") in {
        "auto_approved",
        "approved_by_user",
        "approved_by_agent",
    }


def _save_change_set_v2(
    change_set: dict[str, Any],
    *,
    store: ChangeSetStoreV2 | None = None,
) -> dict[str, Any]:
    saved = (store or get_change_set_store_v2()).save(change_set)
    try:
        publish_change_set_event_v2(saved)
    except Exception:
        logger.exception(
            "failed to publish ChangeSet event",
            extra={"changeSetId": saved.get("changeSetId")},
        )
    return saved


def _append_audit(
    change_set: dict[str, Any],
    *,
    action: str,
    actor_type: str,
    actor_id: str,
    detail: dict[str, Any] | None = None,
) -> None:
    audit_log = change_set.setdefault("auditLog", [])
    if not isinstance(audit_log, list):
        audit_log = []
        change_set["auditLog"] = audit_log
    entry: dict[str, Any] = {
        "action": action,
        "actorType": actor_type,
        "actorId": actor_id,
        "occurredAt": _now_iso(),
    }
    if detail:
        entry["detail"] = deepcopy(detail)
    audit_log.append(entry)


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _table_ref_value(table: dict[str, Any], ref: str) -> Any:
    rows = table.get("rows") if isinstance(table.get("rows"), list) else []
    columns = table.get("columns") if isinstance(table.get("columns"), list) else []
    column_order = (
        table.get("columnOrder")
        if isinstance(table.get("columnOrder"), list)
        else []
    )
    rows_by_id = {
        str(row.get("id")): row
        for row in rows
        if isinstance(row, dict) and row.get("id") is not None
    }
    columns_by_id = {
        str(column.get("id")): column
        for column in columns
        if isinstance(column, dict) and column.get("id") is not None
    }
    if ref == "row_order":
        return [str(row.get("id")) for row in rows if isinstance(row, dict)]
    if ref == "column_order":
        return deepcopy(column_order)
    if ref.startswith("cell:"):
        _, _, suffix = ref.partition("cell:")
        row_id, separator, column_key = suffix.partition(":")
        row = rows_by_id.get(row_id)
        cells = row.get("cells") if isinstance(row, dict) else None
        if not separator or not isinstance(cells, dict):
            return {"exists": False, "value": None}
        return {
            "exists": column_key in cells,
            "value": deepcopy(cells.get(column_key)),
        }
    if ref.startswith("row:"):
        row_id = ref.split(":", 1)[1]
        row = rows_by_id.get(row_id)
        return {"exists": row is not None, "value": deepcopy(row)}
    if ref.startswith("column:"):
        column_id = ref.split(":", 1)[1]
        column = columns_by_id.get(column_id)
        column_key = str(column.get("key") or "") if isinstance(column, dict) else ""
        values = [
            {
                "rowId": str(row.get("id") or ""),
                "exists": (
                    isinstance(row.get("cells"), dict)
                    and column_key in row.get("cells", {})
                ),
                "value": (
                    deepcopy(row.get("cells", {}).get(column_key))
                    if isinstance(row.get("cells"), dict)
                    else None
                ),
            }
            for row in rows
            if isinstance(row, dict)
        ]
        return {
            "exists": column is not None,
            "column": deepcopy(column),
            "values": values,
        }
    return {"unsupportedRef": ref}


def _range_hash(table: dict[str, Any], refs: list[str]) -> str:
    payload = [
        {"ref": ref, "value": _table_ref_value(table, ref)}
        for ref in sorted({str(item) for item in refs if str(item).strip()})
    ]
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _precondition_error(
    change_set: dict[str, Any],
    *,
    state: dict[str, Any],
) -> dict[str, Any] | None:
    preconditions = (
        change_set.get("preconditions")
        if isinstance(change_set.get("preconditions"), dict)
        else {}
    )
    current_version = int(state.get("version") or 0)
    expected_version = preconditions.get("expectedVersion")
    if expected_version is not None and expected_version != current_version:
        return {
            "type": "precondition_failed",
            "reason": "expected_version_mismatch",
            "message": (
                f"ChangeSet expected table version {expected_version}, "
                f"but current version is {current_version}."
            ),
            "statusCode": 409,
            "detail": {
                "expectedVersion": expected_version,
                "currentVersion": current_version,
            },
        }
    expected_range_hash = str(preconditions.get("expectedRangeHash") or "").strip()
    range_refs = (
        preconditions.get("rangeRefs")
        if isinstance(preconditions.get("rangeRefs"), list)
        else []
    )
    table = state.get("table") if isinstance(state.get("table"), dict) else {}
    if expected_range_hash and range_refs:
        current_range_hash = _range_hash(table, range_refs)
        if current_range_hash != expected_range_hash:
            return {
                "type": "precondition_failed",
                "reason": "expected_range_hash_mismatch",
                "message": "ChangeSet target data changed after preview.",
                "statusCode": 409,
                "detail": {
                    "expectedRangeHash": expected_range_hash,
                    "currentRangeHash": current_range_hash,
                    "rangeRefs": deepcopy(range_refs),
                },
            }
    return None


def create_change_set_v2(
    *,
    window_page: dict | None = None,
    table_id: str,
    actor_user_id: str,
    actor_type: str = "user",
    ops: list[dict[str, Any]],
    user_intent: str | None = None,
    approval_mode: str | None = "manual",
    change_set_id: str | None = None,
    tx_id: str | None = None,
    base_version: int | None = None,
    read_set: list[str] | None = None,
    preconditions: dict[str, Any] | None = None,
    meta: dict[str, Any] | None = None,
    preview_id: str | None = None,
    change_type: str = "table_change",
    related_transaction_ids: list[str] | None = None,
    context_pack_ref: dict[str, Any] | None = None,
) -> TableCommandResultV2:
    mode = _normalize_approval_mode(approval_mode)
    if change_type not in {"undo", "redo"}:
        # History links are assigned only by the trusted history endpoints.
        meta = {key: value for key, value in (meta or {}).items() if key not in {"undo_of_transaction_id", "redo_of_transaction_id", "history_root_transaction_id"}}
    ops_error = _validate_ops(ops)
    if ops_error is not None:
        return ops_error
    risk_level, warnings = _risk_for_ops(ops)
    created_at = _now_iso()
    final_change_set_id = change_set_id or _new_change_set_id()
    request_fingerprint = _request_fingerprint(
        table_id=table_id,
        ops=ops,
        user_intent=user_intent,
        approval_mode=mode,
        tx_id=tx_id,
        base_version=base_version,
        read_set=read_set,
        preconditions=preconditions,
        meta=meta,
        preview_id=preview_id,
        change_type=change_type,
        related_transaction_ids=related_transaction_ids,
        context_pack_ref=context_pack_ref,
    )
    existing = get_change_set_store_v2().get(final_change_set_id)
    if existing is not None:
        existing_state = get_table_store_v2().get_table_metadata(
            str(existing.get("tableId") or "")
        )
        if existing_state is None:
            return _make_error("ChangeSet table no longer exists", error_type="not_found")
        denied = require_table_write_access(existing_state, actor_user_id)
        if denied is not None:
            return denied
        existing_fingerprint = str(existing.get("requestFingerprint") or "")
        if existing_fingerprint:
            same_request = existing_fingerprint == request_fingerprint
        else:
            existing_preconditions = (
                existing.get("preconditions")
                if isinstance(existing.get("preconditions"), dict)
                else {}
            )
            supplied_preconditions_match = all(
                existing_preconditions.get(key) == value
                for key, value in (preconditions or {}).items()
            )
            same_request = (
                str(existing.get("tableId") or "") == table_id
                and existing.get("ops") == ops
                and existing.get("baseVersion") == base_version
                and existing.get("readSet", []) == (read_set or [])
                and str(existing.get("approvalMode") or "") == mode
                and str(existing.get("changeType") or "table_change") == change_type
                and str(existing.get("userIntent") or "") == (user_intent or "")
                and supplied_preconditions_match
                and _semantic_meta(existing.get("meta")) == _semantic_meta(meta)
                and existing.get("sourcePreviewId") == preview_id
                and existing.get("relatedTransactionIds", [])
                == (related_transaction_ids or [])
            )
        if same_request:
            table_store = get_table_store_v2()
            existing_state = table_store.get_table_metadata(table_id)
            existing_table = None if window_page is not None else table_store.get_table(table_id)
            return TableCommandResultV2(
                ok=str(existing.get("status") or "") not in {
                    "failed",
                    "conflicted",
                    "rejected",
                    "rejected_by_policy",
                },
                type="change_set",
                table_id=table_id,
                table=deepcopy(existing_table),
                applied_tx=deepcopy(existing.get("appliedTx")),
                current_version=(
                    existing_state.get("version")
                    if isinstance(existing_state, dict)
                    else existing.get("currentVersion")
                ),
                content="change set already exists",
                extra={"changeSet": existing},
                error=deepcopy(existing.get("error") or {}),
            )
        return _make_error(
            "ChangeSet id was already used with a different payload",
            error_type="change_set_id_reused",
            change_set=existing,
        )

    if preview_id:
        preview_error = validate_preview_for_apply_v2(
            preview_id=preview_id,
            table_id=table_id,
            actor_user_id=actor_user_id,
            ops=ops,
            tx_id=tx_id,
            base_version=base_version,
        )
        if preview_error is not None:
            return _make_error(
                str(preview_error.get("message") or "Preview is not valid"),
                error_type=str(preview_error.get("type") or "preview_mismatch"),
                status_code=int(preview_error.get("statusCode") or 409),
            )

    materialized_ops = _materialize_generated_ids(
        ops,
        change_set_id=final_change_set_id,
    )

    preview_result = preview_transaction_v2(
        table_id,
        **({"window_page": window_page} if window_page is not None else {}),
        actor_user_id=actor_user_id,
        ops=materialized_ops,
        tx_id=tx_id,
        base_version=base_version,
        read_set=read_set,
        meta={
            **(meta or {}),
            "change_set_id": final_change_set_id,
            "approval_mode": mode,
        },
    )

    if not preview_result.ok:
        change_set = {
            "changeSetId": final_change_set_id,
            "changeType": change_type,
            "tableId": table_id,
            "baseVersion": base_version,
            "userIntent": user_intent or "",
            "ops": deepcopy(materialized_ops),
            "readSet": deepcopy(read_set or []),
            "preconditions": deepcopy(preconditions or {}),
            "riskLevel": risk_level,
            "approvalMode": mode,
            "approvalState": "conflicted" if preview_result.type == "conflict" else "failed",
            "status": "conflicted" if preview_result.type == "conflict" else "failed",
            "preview": None,
            "warnings": warnings,
            "createdBy": {"type": actor_type, "id": actor_user_id},
            "approvedBy": None,
            "committedTxId": None,
            "createdAt": created_at,
            "updatedAt": created_at,
            "error": deepcopy(preview_result.error),
            "meta": deepcopy(meta or {}),
            "sourcePreviewId": preview_id,
            "auditLog": [],
            "currentVersion": preview_result.current_version,
            "requestFingerprint": request_fingerprint,
            "relatedTransactionIds": deepcopy(related_transaction_ids or []),
            **(
                {
                    "contextPackId": context_pack_ref.get("contextPackId"),
                    "contextPackRef": deepcopy(context_pack_ref),
                }
                if context_pack_ref is not None
                else {}
            ),
        }
        _append_audit(
            change_set,
            action="dry_run_failed",
            actor_type=actor_type,
            actor_id=actor_user_id,
            detail={"error": deepcopy(preview_result.error)},
        )
        _save_change_set_v2(change_set)
        return TableCommandResultV2(
            ok=False,
            type="change_set",
            table_id=table_id,
            current_version=preview_result.current_version,
            content=preview_result.content,
            extra={"changeSet": change_set},
            error=preview_result.error,
        )

    preview = deepcopy(preview_result.preview or {})
    preview_warnings = preview.get("warnings") if isinstance(preview.get("warnings"), list) else []
    all_warnings = [*warnings, *preview_warnings]
    approval_state = _approval_state_for_new_change_set(mode, risk_level, all_warnings)
    status = "awaiting_approval"
    if approval_state == "auto_approved":
        status = "approved"
    elif approval_state in {"rejected_by_policy", "needs_human"}:
        status = approval_state

    applied_preview = preview_result.applied_tx or {}
    original_tx = applied_preview.get("original_tx", {}) if isinstance(applied_preview, dict) else {}
    table_store = get_table_store_v2()
    metadata = table_store.get_table_metadata(table_id)
    table = window_page if window_page is not None else table_store.get_table(table_id) or {}
    state = {**(metadata or {}), "table": table}
    read_refs = (
        original_tx.get("read_set")
        if isinstance(original_tx.get("read_set"), list)
        else []
    )
    write_refs = (
        original_tx.get("write_set")
        if isinstance(original_tx.get("write_set"), list)
        else []
    )
    range_refs = list(dict.fromkeys([*read_refs, *write_refs]))
    resolved_preconditions = deepcopy(preconditions or {})
    current_state_version = (
        int(state.get("version") or table.get("version") or 0)
    )
    resolved_preconditions.setdefault("expectedVersion", current_state_version)
    resolved_preconditions.setdefault("rangeRefs", deepcopy(range_refs))
    resolved_preconditions.setdefault(
        "expectedRangeHash",
        _range_hash(table, range_refs),
    )
    change_set = {
        "changeSetId": final_change_set_id,
        "changeType": change_type,
        "tableId": table_id,
        "baseVersion": base_version if base_version is not None else original_tx.get("base_version"),
        "userIntent": user_intent or "",
        "ops": deepcopy(materialized_ops),
        "readSet": deepcopy(read_set or []),
        "preconditions": resolved_preconditions,
        "riskLevel": risk_level,
        "approvalMode": mode,
        "approvalState": approval_state,
        "status": status,
        "preview": preview,
        **({"windowIndex": window_page["rowIndex"]} if window_page is not None else {}),
        "previewRef": deepcopy(preview_result.preview_ref),
        "warnings": all_warnings,
        "createdBy": {"type": actor_type, "id": actor_user_id},
        "approvedBy": (
            {"type": "system", "id": "auto_safe_policy"}
            if approval_state == "auto_approved"
            else {"type": "agent", "id": actor_user_id}
            if approval_state == "approved_by_agent"
            else None
        ),
        "committedTxId": None,
        "createdAt": created_at,
        "updatedAt": created_at,
        "appliedTxPreview": deepcopy(preview_result.applied_tx),
        "meta": deepcopy(meta or {}),
        "sourcePreviewId": preview_id,
        "auditLog": [],
        "currentVersion": current_state_version,
        "requestFingerprint": request_fingerprint,
        "relatedTransactionIds": deepcopy(related_transaction_ids or []),
        **(
            {
                "contextPackId": context_pack_ref.get("contextPackId"),
                "contextPackRef": deepcopy(context_pack_ref),
            }
            if context_pack_ref is not None
            else {}
        ),
    }
    _append_audit(
        change_set,
        action="created",
        actor_type=actor_type,
        actor_id=actor_user_id,
        detail={
            "approvalMode": mode,
            "riskLevel": risk_level,
            "sourcePreviewId": preview_id,
            "contextPackId": (
                context_pack_ref.get("contextPackId")
                if context_pack_ref is not None
                else None
            ),
        },
    )
    _append_audit(
        change_set,
        action="dry_run_succeeded",
        actor_type="system",
        actor_id="table_preview_service_v2",
        detail={
            "previewId": (
                (preview_result.preview_ref or {}).get("previewId")
                if isinstance(preview_result.preview_ref, dict)
                else None
            ),
            "baseVersion": change_set.get("baseVersion"),
        },
    )
    precondition_error = _precondition_error(change_set, state=state)
    if precondition_error is not None:
        change_set["status"] = "conflicted"
        change_set["approvalState"] = "conflicted"
        change_set["error"] = deepcopy(precondition_error)
        _append_audit(
            change_set,
            action="precondition_failed",
            actor_type="system",
            actor_id="change_set_policy",
            detail=precondition_error,
        )
        _save_change_set_v2(change_set)
        return TableCommandResultV2(
            ok=False,
            type="change_set",
            table_id=table_id,
            current_version=current_state_version,
            content=precondition_error["message"],
            extra={"changeSet": change_set},
            error=precondition_error,
        )
    if approval_state == "auto_approved":
        _append_audit(
            change_set,
            action="auto_approved",
            actor_type="system",
            actor_id="auto_safe_policy",
        )
    elif approval_state in {"rejected_by_policy", "needs_human"}:
        _append_audit(
            change_set,
            action=approval_state,
            actor_type="system",
            actor_id="change_set_policy",
        )
    _save_change_set_v2(change_set)

    if approval_state == "auto_approved":
        return commit_change_set_v2(
            final_change_set_id,
            actor_user_id=actor_user_id,
            actor_type=actor_type,
            tx_id=tx_id,
        )

    is_ok = approval_state not in {"rejected_by_policy", "needs_human"}
    return TableCommandResultV2(
        ok=is_ok,
        type="change_set",
        table_id=table_id,
        current_version=current_state_version,
        content="change set ready" if is_ok else "change set requires manual approval",
        extra={"changeSet": change_set},
        error={} if is_ok else {
            "type": approval_state,
            "message": "ChangeSet is not eligible for this approval mode.",
        },
    )


def create_undo_change_set_v2(*, table_id: str, actor_user_id: str, actor_type: str = "user",
    approval_mode: str | None = "manual", change_set_id: str | None = None, tx_id: str | None = None,
    meta: dict[str, Any] | None = None, context_pack_id: str | None = None,
    capability_context=None, target_transaction_id: str | None = None) -> TableCommandResultV2:
    return _create_history_change_set_v2(action="undo", table_id=table_id, actor_user_id=actor_user_id,
        actor_type=actor_type, approval_mode=approval_mode, change_set_id=change_set_id, tx_id=tx_id,
        meta=meta, context_pack_id=context_pack_id, capability_context=capability_context,
        target_transaction_id=target_transaction_id)


def create_redo_change_set_v2(*, table_id: str, actor_user_id: str, actor_type: str = "user",
    approval_mode: str | None = "manual", change_set_id: str | None = None, tx_id: str | None = None,
    meta: dict[str, Any] | None = None, target_transaction_id: str | None = None) -> TableCommandResultV2:
    return _create_history_change_set_v2(action="redo", table_id=table_id, actor_user_id=actor_user_id,
        actor_type=actor_type, approval_mode=approval_mode, change_set_id=change_set_id, tx_id=tx_id,
        meta=meta, target_transaction_id=target_transaction_id)


def _create_history_change_set_v2(*, action, table_id, actor_user_id, actor_type,
    approval_mode, change_set_id, tx_id, meta, target_transaction_id=None,
    context_pack_id=None, capability_context=None):
    store = get_table_store_v2()
    state = store.get_table_metadata(table_id)
    if state is None:
        return _make_error(f"table not found: {table_id}", error_type="not_found")
    denied = require_table_write_access(state, actor_user_id)
    if denied is not None:
        return denied
    session_id = (meta or {}).get("history_session_id")
    if session_id is not None and (not isinstance(session_id, str) or not session_id or len(session_id) > 100):
        return _make_error("Invalid history session", error_type="invalid_history_session")
    # An idempotent retry binds to its original proposal, even after the candidate moved.
    existing = get_change_set_store_v2().get(change_set_id) if change_set_id else None
    if existing is not None:
        original = (existing.get("appliedTxPreview") or {}).get("original_tx") or {}
        old_meta = existing.get("meta") or {}
        if (existing.get("tableId") != table_id or existing.get("changeType") != action
            or (existing.get("createdBy") or {}).get("id") != actor_user_id
            or old_meta.get("history_session_id") != session_id
            or (tx_id and original.get("id") != tx_id)
            or (target_transaction_id and old_meta.get(f"{action}_of_transaction_id") != target_transaction_id)):
            return _make_error("History proposal id was already used with a different request", error_type="change_set_id_reused")
        return get_change_set_v2(change_set_id, actor_user_id=actor_user_id)
    history_scope = {
        "actor_user_id": actor_user_id,
        "owner": resolve_table_role(state, actor_user_id) == "owner",
        "session_id": session_id,
    }
    latest = store.get_latest_history(table_id) if action == "undo" else None
    newest_undo, _ = history_candidates([latest] if latest is not None else [], **history_scope)
    table = store.get_table(table_id) if newest_undo else None
    if table is not None and table.get("version") == state.get("version"):
        # An ordinary latest edit in this history scope needs no earlier entries.
        history = candidates = newest_undo
    else:
        history = store.get_history(table_id)
        undo, redo = history_candidates(history, **history_scope)
        candidates = undo if action == "undo" else redo
        table = store.get_table(table_id) if candidates else None
    if not candidates:
        return _make_error(f"No transaction is available to {action}", error_type=f"nothing_to_{action}")
    source = candidates[-1]
    if target_transaction_id and source.get("id") != target_transaction_id:
        return _make_error("History candidate changed. Refresh and try again.", error_type="history_conflict", status_code=409)
    if not table or history_target_changed(source, history, table, **history_scope):
        return _make_error("The history target changed. Refresh and review the current values before trying again.", error_type="history_conflict", status_code=409)
    try:
        applied_tx = AppliedTx.from_dict(source)
        reverse_tx = store.engine.generate_reverse_transaction(applied_tx, int(state.get("version") or 0), tx_id=tx_id or "tx_" + uuid.uuid4().hex)
    except (KeyError, TypeError, ValueError) as exc:
        return _make_error(f"Unable to build {action} proposal: {exc}", error_type=f"{action}_preview_failed")
    reverse_ops = [op.to_dict() for op in reverse_tx.ops]
    context_pack_ref = None
    if context_pack_id:
        if capability_context is None:
            raise ValueError("capability_context is required with context_pack_id")
        context_pack_ref = validate_context_pack_for_change_set_v2(capability_context, context_pack_id,
            table_id=table_id, ops=reverse_ops, operation_alias="undo_last")
    root = history_meta(source).get("history_root_transaction_id") or applied_tx.id
    return create_change_set_v2(table_id=table_id, actor_user_id=actor_user_id, actor_type=actor_type,
        ops=reverse_ops, user_intent=f"{action.title()} transaction {applied_tx.id}", approval_mode=approval_mode,
        change_set_id=change_set_id, tx_id=reverse_tx.id, base_version=reverse_tx.base_version,
        read_set=deepcopy(reverse_tx.read_set), meta={"source": actor_type, **(meta or {}),
            "undo_of_transaction_id": applied_tx.id if action == "undo" else None,
            "redo_of_transaction_id": applied_tx.id if action == "redo" else None,
            "history_root_transaction_id": root}, change_type=action,
        related_transaction_ids=[applied_tx.id, root] if root != applied_tx.id else [root], context_pack_ref=context_pack_ref)


def get_change_set_v2(change_set_id: str, *, actor_user_id: str) -> TableCommandResultV2:
    change_set = get_change_set_store_v2().get(change_set_id)
    if change_set is None:
        return _make_error(f"ChangeSet not found: {change_set_id}", error_type="not_found")
    state = get_table_store_v2().get_table_metadata(
        str(change_set.get("tableId") or "")
    )
    if state is None:
        return _make_error("ChangeSet table no longer exists", error_type="not_found")
    denied = require_table_read_access(state, actor_user_id)
    if denied is not None:
        return denied
    return TableCommandResultV2(
        ok=True,
        type="change_set",
        table_id=str(change_set.get("tableId") or ""),
        current_version=state.get("version"),
        content="ok",
        extra={"changeSet": change_set},
    )


def cancel_change_set_v2(
    change_set_id: str,
    *,
    actor_user_id: str,
    actor_type: str = "user",
    reason: str | None = None,
) -> TableCommandResultV2:
    """Cancel a pending proposal without deleting audit history or mutating table data."""
    store = get_change_set_store_v2()
    change_set = store.get(change_set_id)
    if change_set is None:
        return _make_error(f"ChangeSet not found: {change_set_id}", error_type="not_found")
    table_id = str(change_set.get("tableId") or "")
    state = get_table_store_v2().get_table_metadata(table_id)
    if state is None:
        return _make_error("ChangeSet table no longer exists", error_type="not_found")
    denied = require_table_write_access(state, actor_user_id)
    if denied is not None:
        return denied

    current_status = str(change_set.get("status") or "")
    if current_status == "cancelled":
        return TableCommandResultV2(
            ok=True,
            type="change_set",
            table_id=table_id,
            current_version=state.get("version"),
            content="change set already cancelled",
            extra={"changeSet": change_set},
        )
    if current_status in {
        "committing",
        "committed",
        "failed",
        "conflicted",
        "rejected",
        "rejected_by_policy",
        "cancelled",
    }:
        return _make_error(
            f"ChangeSet cannot be cancelled from status: {current_status}",
            error_type="invalid_change_set_state",
            change_set=change_set,
        )

    now = _now_iso()
    change_set["status"] = "cancelled"
    change_set["approvalState"] = "cancelled"
    change_set["cancelReason"] = reason or ""
    change_set["cancelledBy"] = {"type": actor_type, "id": actor_user_id}
    change_set["updatedAt"] = now
    _append_audit(
        change_set,
        action="cancelled",
        actor_type=actor_type,
        actor_id=actor_user_id,
        detail={"reason": reason or ""},
    )
    _save_change_set_v2(change_set, store=store)
    return TableCommandResultV2(
        ok=True,
        type="change_set",
        table_id=table_id,
        current_version=state.get("version"),
        content="change set cancelled",
        extra={"changeSet": change_set},
    )


def list_change_sets_v2(
    table_id: str,
    *,
    actor_user_id: str,
    limit: int = 50,
    offset: int = 0,
    status: str | None = None,
) -> TableCommandResultV2:
    state = get_table_store_v2().get_table_metadata(table_id)
    if state is None:
        return _make_error(f"table not found: {table_id}", error_type="not_found")
    denied = require_table_read_access(state, actor_user_id)
    if denied is not None:
        return denied
    bounded_limit = int(limit)
    bounded_offset = int(offset)
    if bounded_limit < 1 or bounded_limit > 200:
        return _make_error(
            "limit must be between 1 and 200",
            error_type="invalid_tool_input",
            status_code=422,
        )
    if bounded_offset < 0:
        return _make_error(
            "offset must be non-negative",
            error_type="invalid_tool_input",
            status_code=422,
        )
    normalized_status = (status or "").strip() or None
    store = get_change_set_store_v2()
    items = store.list_for_table(
        table_id,
        limit=bounded_limit,
        offset=bounded_offset,
        status=normalized_status,
    )
    total = store.count_for_table(table_id, status=normalized_status)
    return TableCommandResultV2(
        ok=True,
        type="change_sets",
        table_id=table_id,
        current_version=state.get("version"),
        content="ok",
        extra={
            "changeSets": items,
            "total": total,
            "offset": bounded_offset,
            "limit": bounded_limit,
            "statusFilter": normalized_status,
            "hasMore": bounded_offset + len(items) < total,
            "nextOffset": (
                bounded_offset + len(items)
                if bounded_offset + len(items) < total
                else None
            ),
        },
    )


def review_change_set_v2(
    change_set_id: str,
    *,
    actor_user_id: str,
    action: str,
    reviewer_type: str = "user",
    reviewer_id: str | None = None,
    reason: str | None = None,
    commit_after_approval: bool = False,
) -> TableCommandResultV2:
    change_set = get_change_set_store_v2().get(change_set_id)
    if change_set is None:
        return _make_error(f"ChangeSet not found: {change_set_id}", error_type="not_found")
    state = get_table_store_v2().get_table_metadata(
        str(change_set.get("tableId") or "")
    )
    if state is None:
        return _make_error("ChangeSet table no longer exists", error_type="not_found")
    denied = require_table_write_access(state, actor_user_id)
    if denied is not None:
        return denied

    current_status = str(change_set.get("status") or "")
    if current_status in {
        "committed",
        "failed",
        "conflicted",
        "rejected",
        "rejected_by_policy",
        "cancelled",
    }:
        return _make_error(
            f"ChangeSet cannot be reviewed from status: {current_status}",
            error_type="invalid_change_set_state",
            change_set=change_set,
        )
    now = _now_iso()
    reviewer = {
        "type": reviewer_type,
        "id": reviewer_id or actor_user_id,
        "reason": reason or "",
        "reviewedAt": now,
    }
    if action == "reject":
        change_set["approvalState"] = "rejected"
        change_set["status"] = "rejected"
        change_set["approvedBy"] = reviewer
        _append_audit(
            change_set,
            action="rejected",
            actor_type=reviewer_type,
            actor_id=reviewer["id"],
            detail={"reason": reason or ""},
        )
    else:
        mode = str(change_set.get("approvalMode") or "manual")
        if mode == "agent_review" or reviewer_type == "agent":
            change_set["approvalState"] = "approved_by_agent"
        else:
            change_set["approvalState"] = "approved_by_user"
        change_set["status"] = "approved"
        change_set["approvedBy"] = reviewer
        _append_audit(
            change_set,
            action="approved",
            actor_type=reviewer_type,
            actor_id=reviewer["id"],
            detail={
                "approvalState": change_set["approvalState"],
                "reason": reason or "",
            },
        )
    change_set["updatedAt"] = now
    _save_change_set_v2(change_set)

    if action == "approve" and commit_after_approval:
        return commit_change_set_v2(
            change_set_id,
            actor_user_id=actor_user_id,
            actor_type=reviewer_type,
        )

    return TableCommandResultV2(
        ok=True,
        type="change_set",
        table_id=str(change_set.get("tableId") or ""),
        content="change set reviewed",
        extra={"changeSet": change_set},
    )


def commit_change_set_v2(
    change_set_id: str,
    *,
    actor_user_id: str,
    actor_type: str = "user",
    tx_id: str | None = None,
) -> TableCommandResultV2:
    change_set = get_change_set_store_v2().get(change_set_id)
    if change_set is None:
        return _make_error(f"ChangeSet not found: {change_set_id}", error_type="not_found")
    table_id = str(change_set.get("tableId") or "")
    table_store = get_table_store_v2()
    metadata = table_store.get_table_metadata(table_id)
    if metadata is None:
        return _make_error("ChangeSet table no longer exists", error_type="not_found")
    denied = require_table_write_access(metadata, actor_user_id)
    if denied is not None:
        return denied
    if str(change_set.get("status") or "") == "committed":
        return TableCommandResultV2(
            ok=True,
            type="change_set",
            table_id=str(change_set.get("tableId") or ""),
            content="change set already committed",
            extra={"changeSet": change_set},
        )
    if not _can_commit(change_set):
        return _make_error(
            "ChangeSet is not approved for commit",
            error_type="approval_required",
            change_set=change_set,
        )

    window_index = change_set.get("windowIndex")
    if window_index is not None:
        from app.services.window_edits import enabled
        if not enabled(table_store) or change_set["createdBy"]["id"] != actor_user_id:
            return _make_error("Window edit unavailable", error_type="permission_denied", status_code=403)
        table = table_store.read_row_slice(table_id, window_index, 1)
        if table and metadata["version"] != table["version"]:
            return _make_error("Table changed during approval", error_type="conflict", status_code=409)
    else:
        table = table_store.get_table(table_id)
    if table is None:
        return _make_error("ChangeSet table no longer exists", error_type="not_found")
    state = {**metadata, "table": table}
    precondition_error = _precondition_error(change_set, state=state)
    if precondition_error is not None:
        change_set["status"] = "conflicted"
        change_set["error"] = deepcopy(precondition_error)
        change_set["updatedAt"] = _now_iso()
        _append_audit(
            change_set,
            action="precondition_failed",
            actor_type="system",
            actor_id="change_set_policy",
            detail=precondition_error,
        )
        _save_change_set_v2(change_set)
        return TableCommandResultV2(
            ok=False,
            type="change_set",
            table_id=table_id,
            current_version=state.get("version"),
            content=precondition_error["message"],
            extra={"changeSet": change_set},
            error=precondition_error,
        )

    from app.services.collaboration_service_v2 import (
        begin_change_set_edit_lease_commit_v2,
        finish_change_set_edit_lease_commit_v2,
    )

    change_set_meta = (
        change_set.get("meta") if isinstance(change_set.get("meta"), dict) else {}
    )
    lease_error = begin_change_set_edit_lease_commit_v2(
        state,
        actor_user_id,
        change_set_meta,
    )
    if lease_error is not None:
        return _make_error(
            str(lease_error["message"]),
            error_type=str(lease_error["type"]),
            status_code=int(lease_error["statusCode"]),
            change_set=change_set,
        )

    now = _now_iso()
    change_set["status"] = "committing"
    change_set["updatedAt"] = now
    _append_audit(
        change_set,
        action="commit_started",
        actor_type=actor_type,
        actor_id=actor_user_id,
    )
    _save_change_set_v2(change_set)

    applied_preview = (
        change_set.get("appliedTxPreview")
        if isinstance(change_set.get("appliedTxPreview"), dict)
        else {}
    )
    original_tx = (
        applied_preview.get("original_tx")
        if isinstance(applied_preview.get("original_tx"), dict)
        else {}
    )
    effective_tx_id = tx_id or original_tx.get("id")
    source_preview_id = str(change_set.get("sourcePreviewId") or "").strip()
    generated_preview_ref = (
        change_set.get("previewRef")
        if isinstance(change_set.get("previewRef"), dict)
        else {}
    )
    commit_preview_id = source_preview_id or str(
        generated_preview_ref.get("previewId") or ""
    ).strip()
    try:
        result = execute_table_transaction_v2(
            **({"window_index": window_index} if window_index is not None else {}),
            table_id=table_id,
            actor_user_id=actor_user_id,
            ops=deepcopy(change_set.get("ops") or []),
            tx_id=effective_tx_id,
            base_version=change_set.get("baseVersion"),
            read_set=deepcopy(change_set.get("readSet") or []),
            meta={
                **(deepcopy(change_set.get("meta") or {})),
                "change_set_id": change_set_id,
                "approval_mode": change_set.get("approvalMode"),
                "approval_state": change_set.get("approvalState"),
                "risk_level": change_set.get("riskLevel"),
            },
            preview_id=commit_preview_id or None,
        )
    finally:
        finish_change_set_edit_lease_commit_v2(
            state,
            actor_user_id,
            change_set_meta,
        )
    if not result.ok:
        change_set["status"] = "conflicted" if result.type == "conflict" else "failed"
        change_set["error"] = deepcopy(result.error)
        change_set["updatedAt"] = _now_iso()
        _append_audit(
            change_set,
            action="commit_failed",
            actor_type="system",
            actor_id="table_engine_v2",
            detail={"error": deepcopy(result.error)},
        )
        _save_change_set_v2(change_set)
        return TableCommandResultV2(
            ok=False,
            type="change_set",
            table_id=str(change_set.get("tableId") or ""),
            current_version=result.current_version,
            content=result.content,
            extra={"changeSet": change_set},
            error=result.error,
        )

    applied_tx = result.applied_tx or {}
    change_set["status"] = "committed"
    change_set["committedTxId"] = applied_tx.get("id") or tx_id
    change_set["committedAt"] = _now_iso()
    change_set["updatedAt"] = change_set["committedAt"]
    change_set["appliedTx"] = deepcopy(applied_tx)
    change_set["currentVersion"] = result.current_version
    _append_audit(
        change_set,
        action="committed",
        actor_type="system",
        actor_id="table_engine_v2",
        detail={
            "transactionId": change_set["committedTxId"],
            "currentVersion": result.current_version,
        },
    )
    _save_change_set_v2(change_set)

    return TableCommandResultV2(
        ok=True,
        type="change_set",
        table_id=str(change_set.get("tableId") or ""),
        table=result.table,
        current_version=result.current_version,
        applied_tx=applied_tx,
        content="change set committed",
        extra={"changeSet": change_set},
    )
