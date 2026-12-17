"""Short-lived, server-authored Context Packs for safe Agent writes."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import time
from typing import Any
import uuid

from app.capabilities.context import CapabilityContext
from app.services.table_headless_service_v2 import describe_table_v2


DEFAULT_CONTEXT_PACK_TTL_SECONDS = 15 * 60
DEFAULT_MAX_AFFECTED_ROWS = 500
DEFAULT_MAX_AFFECTED_CELLS = 5000

SAFE_CONTEXT_PACK_OPS = frozenset(
    {
        "update_cell",
        "batch_update",
        "add_row",
        "delete_row",
        "move_row",
        "resize_row",
        "add_column",
        "delete_column",
        "move_column",
        "resize_column",
        "merge_cells",
        "unmerge_cells",
        "undo_last",
    }
)


class ContextPackError(ValueError):
    def __init__(
        self,
        error_type: str,
        message: str,
        *,
        status_code: int = 422,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_type = error_type
        self.status_code = status_code
        self.details = details or {}


def _now() -> float:
    return time.time()


def _iso_timestamp(value: float) -> str:
    return datetime.fromtimestamp(value, timezone.utc).isoformat().replace("+00:00", "Z")


def _env_positive_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name) or default))
    except ValueError:
        return default


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _fingerprint(value: Any) -> str:
    return "sha256:" + hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _public_context_pack(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "contextPackId": record["contextPackId"],
        "requestId": record.get("requestId"),
        "workspaceId": record.get("workspaceId"),
        "tableId": record["tableId"],
        "tableName": record.get("tableName"),
        "baseVersion": record["baseVersion"],
        "schemaHash": record["schemaHash"],
        "contextEpoch": record["contextEpoch"],
        "operationScope": deepcopy(record["operationScope"]),
        "generatedAt": record["generatedAt"],
        "expiresAt": record["expiresAt"],
        "descriptor": deepcopy(record["descriptor"]),
    }


def _context_pack_ref(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "contextPackId": record["contextPackId"],
        "baseVersion": record["baseVersion"],
        "schemaHash": record["schemaHash"],
        "contextEpoch": record["contextEpoch"],
        "operationScope": deepcopy(record["operationScope"]),
        "expiresAt": record["expiresAt"],
    }


class InMemoryContextPackStoreV2:
    def __init__(self) -> None:
        self._records: dict[str, dict[str, Any]] = {}

    def put(self, record: dict[str, Any]) -> dict[str, Any]:
        self._cleanup_expired()
        context_pack_id = str(record.get("contextPackId") or "")
        if not context_pack_id:
            raise ValueError("contextPackId is required")
        self._records[context_pack_id] = deepcopy(record)
        return deepcopy(record)

    def get(self, context_pack_id: str) -> dict[str, Any] | None:
        self._cleanup_expired()
        record = self._records.get(context_pack_id)
        return deepcopy(record) if record is not None else None

    def _cleanup_expired(self) -> None:
        now = _now()
        expired = [
            context_pack_id
            for context_pack_id, record in self._records.items()
            if float(record.get("_expiresAtEpoch") or 0) <= now
        ]
        for context_pack_id in expired:
            self._records.pop(context_pack_id, None)


_context_pack_store_v2 = InMemoryContextPackStoreV2()


def get_context_pack_store_v2() -> InMemoryContextPackStoreV2:
    return _context_pack_store_v2


def reset_context_pack_store_v2(
    store: InMemoryContextPackStoreV2 | None = None,
) -> InMemoryContextPackStoreV2:
    global _context_pack_store_v2
    _context_pack_store_v2 = store or InMemoryContextPackStoreV2()
    return _context_pack_store_v2


def _normalize_allowed_ops(allowed_ops: list[str] | None) -> list[str]:
    requested = (
        sorted(SAFE_CONTEXT_PACK_OPS)
        if allowed_ops is None
        else list(dict.fromkeys(str(item).strip() for item in allowed_ops if str(item).strip()))
    )
    if not requested:
        raise ContextPackError(
            "invalid_tool_input",
            "allowed_ops must contain at least one operation",
        )
    unsupported = sorted(set(requested) - SAFE_CONTEXT_PACK_OPS)
    if unsupported:
        raise ContextPackError(
            "operation_scope_unsupported",
            "Context Pack requested unsupported operations",
            details={"unsupportedOps": unsupported},
        )
    return requested


def _bounded_limit(requested: int | None, *, env_name: str, default: int) -> int:
    server_max = _env_positive_int(env_name, default)
    if requested is None:
        return server_max
    try:
        value = int(requested)
    except (TypeError, ValueError) as exc:
        raise ContextPackError("invalid_tool_input", f"{env_name} limit must be an integer") from exc
    if value < 1:
        raise ContextPackError("invalid_tool_input", f"{env_name} limit must be positive")
    return min(value, server_max)


def build_context_pack_v2(
    context: CapabilityContext,
    table_id: str,
    *,
    allowed_ops: list[str] | None = None,
    max_affected_rows: int | None = None,
    max_affected_cells: int | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    descriptor = describe_table_v2(table_id, actor_user_id=context.actor_user_id)
    if not descriptor.get("capabilities", {}).get("canCreateChangeSet"):
        raise ContextPackError(
            "permission_denied",
            "The current actor may read this table but cannot propose changes.",
            status_code=403,
        )

    table_workspace_id = str(descriptor.get("workspaceId") or "").strip() or None
    if context.workspace_id and table_workspace_id and context.workspace_id != table_workspace_id:
        raise ContextPackError(
            "stale_context",
            "The active workspace does not contain the requested table.",
            status_code=409,
            details={
                "contextWorkspaceId": context.workspace_id,
                "tableWorkspaceId": table_workspace_id,
            },
        )

    normalized_ops = _normalize_allowed_ops(allowed_ops)
    operation_scope = {
        "allowedOps": normalized_ops,
        "maxAffectedRows": _bounded_limit(
            max_affected_rows,
            env_name="AITABLE_CONTEXT_PACK_MAX_AFFECTED_ROWS",
            default=DEFAULT_MAX_AFFECTED_ROWS,
        ),
        "maxAffectedCells": _bounded_limit(
            max_affected_cells,
            env_name="AITABLE_CONTEXT_PACK_MAX_AFFECTED_CELLS",
            default=DEFAULT_MAX_AFFECTED_CELLS,
        ),
        "requiresConfirmation": True,
    }
    workspace_id = table_workspace_id or context.workspace_id
    base_version = int(descriptor.get("version") or 0)
    schema_hash = str(descriptor.get("schemaHash") or "")
    key = str(idempotency_key or "").strip()
    if len(key) > 160:
        raise ContextPackError("invalid_tool_input", "idempotency_key must not exceed 160 characters")
    id_payload = {
        "actorId": context.actor_user_id,
        "workspaceId": workspace_id,
        "tableId": table_id,
        "contextEpoch": context.context_epoch,
        "baseVersion": base_version,
        "schemaHash": schema_hash,
        "idempotencyKey": key,
    }
    context_pack_id = (
        "ctx_" + hashlib.sha256(_canonical_json(id_payload).encode("utf-8")).hexdigest()[:24]
        if key
        else "ctx_" + uuid.uuid4().hex[:24]
    )
    now = _now()
    ttl = _env_positive_int("AITABLE_CONTEXT_PACK_TTL_SECONDS", DEFAULT_CONTEXT_PACK_TTL_SECONDS)
    request_payload = {
        **id_payload,
        "operationScope": operation_scope,
        "tenantId": context.tenant_id,
        "conversationId": context.conversation_id,
    }
    record = {
        "contextPackId": context_pack_id,
        "requestId": context.request_id,
        "actorUserId": context.actor_user_id,
        "actorType": context.actor_type,
        "tenantId": context.tenant_id,
        "workspaceId": workspace_id,
        "conversationId": context.conversation_id,
        "tableId": table_id,
        "tableName": descriptor.get("name"),
        "baseVersion": base_version,
        "schemaHash": schema_hash,
        "contextEpoch": context.context_epoch,
        "operationScope": operation_scope,
        "generatedAt": _iso_timestamp(now),
        "expiresAt": _iso_timestamp(now + ttl),
        "_expiresAtEpoch": now + ttl,
        "_requestFingerprint": _fingerprint(request_payload),
        "descriptor": {
            "rowCount": int(descriptor.get("rowCount") or 0),
            "columnCount": int(descriptor.get("columnCount") or 0),
            "mergeCount": int(descriptor.get("mergeCount") or 0),
        },
        "_merges": deepcopy(descriptor.get("merges") or []),
    }

    store = get_context_pack_store_v2()
    existing = store.get(context_pack_id)
    if existing is not None:
        if existing.get("_requestFingerprint") != record["_requestFingerprint"]:
            raise ContextPackError(
                "idempotency_conflict",
                "The Context Pack idempotency key was reused with different limits or operations.",
                status_code=409,
            )
        return _public_context_pack(existing)
    store.put(record)
    return _public_context_pack(record)


def _target_identity(target: Any, fallback: str) -> str:
    if isinstance(target, dict):
        return f"{target.get('by')}:{target.get('value')}"
    return fallback


def _merge_impact(record: dict[str, Any], merge_id: str) -> tuple[int, int]:
    for merge in record.get("_merges") or []:
        if not isinstance(merge, dict) or str(merge.get("id") or "") != merge_id:
            continue
        row_ids = merge.get("rowIds") or merge.get("row_ids") or []
        column_keys = merge.get("columnKeys") or merge.get("column_keys") or []
        rows = max(1, len(row_ids))
        columns = max(1, len(column_keys))
        return rows, rows * columns
    return 1, 1


def _estimate_impact(record: dict[str, Any], ops: list[dict[str, Any]]) -> dict[str, int]:
    affected_rows: set[str] = set()
    anonymous_rows = 0
    affected_cells = 0
    row_count = int(record.get("descriptor", {}).get("rowCount") or 0)
    column_count = int(record.get("descriptor", {}).get("columnCount") or 0)

    for index, op in enumerate(ops):
        op_name = str(op.get("op") or "")
        if op_name == "update_cell":
            affected_rows.add(_target_identity(op.get("target"), f"update:{index}"))
            affected_cells += 1
        elif op_name == "batch_update":
            updates = op.get("updates") if isinstance(op.get("updates"), list) else []
            for update_index, update in enumerate(updates):
                if not isinstance(update, dict):
                    continue
                affected_rows.add(
                    _target_identity(update.get("target"), f"batch:{index}:{update_index}")
                )
                affected_cells += 1
        elif op_name == "add_row":
            anonymous_rows += 1
            cells = op.get("cells") if isinstance(op.get("cells"), dict) else {}
            affected_cells += max(1, len(cells))
        elif op_name == "delete_row":
            affected_rows.add(_target_identity(op.get("target"), f"delete:{index}"))
            affected_cells += max(1, column_count)
        elif op_name in {"move_row", "resize_row"}:
            affected_rows.add(_target_identity(op.get("target"), f"row:{index}"))
        elif op_name in {"add_column", "delete_column"}:
            anonymous_rows += max(1, row_count)
            affected_cells += max(1, row_count)
        elif op_name in {"move_column", "resize_column"}:
            anonymous_rows += max(1, row_count)
        elif op_name == "merge_cells":
            rows = max(1, len(op.get("row_ids") or []))
            columns = max(1, len(op.get("column_keys") or []))
            anonymous_rows += rows
            affected_cells += rows * columns
        elif op_name == "unmerge_cells":
            rows, cells = _merge_impact(record, str(op.get("merge_id") or ""))
            anonymous_rows += rows
            affected_cells += cells

    return {
        "affectedRows": len(affected_rows) + anonymous_rows,
        "affectedCells": affected_cells,
    }


def validate_context_pack_for_change_set_v2(
    context: CapabilityContext,
    context_pack_id: str,
    *,
    table_id: str,
    ops: list[dict[str, Any]],
    operation_alias: str | None = None,
) -> dict[str, Any]:
    context_pack_id = str(context_pack_id or "").strip()
    if not context_pack_id:
        raise ContextPackError(
            "context_pack_required",
            "A current context_pack_id is required for safe ChangeSet creation.",
        )
    record = get_context_pack_store_v2().get(context_pack_id)
    if record is None:
        raise ContextPackError(
            "stale_context",
            "The Context Pack is missing or expired. Build a new Context Pack.",
            status_code=409,
        )

    mismatches: dict[str, Any] = {}
    expected_pairs = {
        "actorUserId": context.actor_user_id,
        "tenantId": context.tenant_id,
        "conversationId": context.conversation_id,
        "tableId": table_id,
    }
    if context.workspace_id is not None:
        expected_pairs["workspaceId"] = context.workspace_id
    for field, expected in expected_pairs.items():
        if record.get(field) != expected:
            mismatches[field] = {"expected": expected, "actual": record.get(field)}
    if mismatches:
        raise ContextPackError(
            "context_pack_mismatch",
            "The Context Pack does not belong to the current actor or table context.",
            status_code=409,
            details={"mismatches": mismatches},
        )
    if int(record.get("contextEpoch") or 0) != context.context_epoch:
        raise ContextPackError(
            "stale_context",
            "The active context changed after this Context Pack was built.",
            status_code=409,
            details={
                "contextPackEpoch": record.get("contextEpoch"),
                "currentContextEpoch": context.context_epoch,
            },
        )

    descriptor = describe_table_v2(table_id, actor_user_id=context.actor_user_id)
    stale_fields: dict[str, Any] = {}
    if int(descriptor.get("version") or 0) != int(record.get("baseVersion") or 0):
        stale_fields["baseVersion"] = {
            "expected": record.get("baseVersion"),
            "actual": descriptor.get("version"),
        }
    if str(descriptor.get("schemaHash") or "") != str(record.get("schemaHash") or ""):
        stale_fields["schemaHash"] = {
            "expected": record.get("schemaHash"),
            "actual": descriptor.get("schemaHash"),
        }
    if stale_fields:
        raise ContextPackError(
            "stale_context",
            "The table changed after this Context Pack was built.",
            status_code=409,
            details={"mismatches": stale_fields},
        )

    allowed_ops = set(record.get("operationScope", {}).get("allowedOps") or [])
    requested_ops = {operation_alias} if operation_alias else {
        str(op.get("op") or "") for op in ops if isinstance(op, dict)
    }
    disallowed = sorted(requested_ops - allowed_ops)
    if disallowed:
        raise ContextPackError(
            "operation_scope_exceeded",
            "The ChangeSet contains operations outside the Context Pack scope.",
            status_code=409,
            details={"disallowedOps": disallowed, "allowedOps": sorted(allowed_ops)},
        )

    impact = _estimate_impact(record, ops)
    scope = record["operationScope"]
    if (
        impact["affectedRows"] > int(scope["maxAffectedRows"])
        or impact["affectedCells"] > int(scope["maxAffectedCells"])
    ):
        raise ContextPackError(
            "operation_scope_exceeded",
            "The ChangeSet exceeds the Context Pack affected-data limits.",
            status_code=409,
            details={
                **impact,
                "maxAffectedRows": scope["maxAffectedRows"],
                "maxAffectedCells": scope["maxAffectedCells"],
            },
        )
    return _context_pack_ref(record)
