"""Budgeted, model-safe table reads for headless clients."""

from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from typing import Any

from app.expr import evaluate_table
from app.services.table_access_v2 import require_table_read_access, resolve_table_role
from app.services.table_store_provider_v2 import get_table_store_v2


DEFAULT_PAGE_SIZE = 50
DEFAULT_MAX_ROWS = 200
DEFAULT_MAX_COLUMNS = 50
DEFAULT_MAX_BYTES = 256 * 1024
DEFAULT_CURSOR_TTL_SECONDS = 15 * 60

FILTER_OPERATORS = frozenset(
    {
        "eq",
        "neq",
        "gt",
        "gte",
        "lt",
        "lte",
        "contains",
        "starts_with",
        "ends_with",
        "in",
        "is_null",
        "not_null",
    }
)

AGGREGATE_FUNCTIONS = frozenset(
    {"count", "count_non_null", "count_distinct", "sum", "avg", "min", "max"}
)
NUMERIC_AGGREGATE_FUNCTIONS = frozenset({"sum", "avg"})


class HeadlessTableError(ValueError):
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


def _env_limit(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name) or default))
    except ValueError:
        return default


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _schema_hash(table: dict[str, Any]) -> str:
    payload = {
        "columns": table.get("columns") if isinstance(table.get("columns"), list) else [],
        "columnOrder": table.get("columnOrder") if isinstance(table.get("columnOrder"), list) else [],
    }
    return "sha256:" + hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _state_and_table(table_id: str, actor_user_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    store = get_table_store_v2()
    state = store.get_table_metadata(table_id)
    if state is None:
        raise HeadlessTableError("not_found", f"table not found: {table_id}", status_code=404)
    denied = require_table_read_access(state, actor_user_id)
    if denied is not None:
        raw_error = denied.error or {}
        raise HeadlessTableError(
            str(raw_error.get("type") or "permission_denied"),
            str(raw_error.get("message") or denied.content or "table read denied"),
            status_code=int(raw_error.get("statusCode") or 403),
        )
    table = store.get_table(table_id)
    if table is None:
        raise HeadlessTableError("not_found", f"table not found: {table_id}", status_code=404)
    return state, table


def describe_table_v2(table_id: str, *, actor_user_id: str) -> dict[str, Any]:
    state, table = _state_and_table(table_id, actor_user_id)
    columns = table.get("columns") if isinstance(table.get("columns"), list) else []
    rows = table.get("rows") if isinstance(table.get("rows"), list) else []
    meta = table.get("meta") if isinstance(table.get("meta"), dict) else {}
    source = state.get("source") if isinstance(state.get("source"), dict) else {}
    role = resolve_table_role(state, actor_user_id)
    merges = table.get("merges") if isinstance(table.get("merges"), list) else []

    descriptor_columns: list[dict[str, Any]] = []
    for column in columns:
        if not isinstance(column, dict):
            continue
        item: dict[str, Any] = {
            "id": str(column.get("id") or ""),
            "key": str(column.get("key") or ""),
            "title": str(column.get("title") or column.get("name") or column.get("key") or ""),
            "type": str(column.get("type") or "text"),
            "writable": role in {"owner", "editor"} and not bool(column.get("expr")),
        }
        semantic_type = column.get("semanticType")
        if semantic_type is not None:
            item["semanticType"] = semantic_type
        descriptor_columns.append(item)

    return {
        "tableId": table_id,
        "workspaceId": source.get("workspaceId"),
        "name": str(meta.get("name") or state.get("name") or table_id),
        "description": str(meta.get("description") or ""),
        "version": int(table.get("version") or state.get("version") or 0),
        "schemaHash": _schema_hash(table),
        "rowCount": len(rows),
        "columnCount": len(descriptor_columns),
        "columns": descriptor_columns,
        "mergeCount": len(merges),
        "merges": deepcopy(merges),
        "view": {
            "hasHiddenRows": bool(table.get("hiddenRows")),
            "hasFilters": bool(table.get("filters")),
            "hasMergedCells": bool(merges),
        },
        "capabilities": {
            "canRead": role is not None,
            "canCreateChangeSet": role in {"owner", "editor"},
            "canDirectWrite": False,
        },
    }


def _cursor_secret() -> bytes:
    return (
        os.getenv("AITABLE_HEADLESS_CURSOR_SECRET")
        or os.getenv("SAAS_AUTH_SECRET")
        or "aitable-headless-local-dev-only"
    ).encode("utf-8")


def _encode_cursor(payload: dict[str, Any]) -> str:
    raw = _canonical_json(payload).encode("utf-8")
    signature = hmac.new(_cursor_secret(), raw, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(raw + signature).decode("ascii").rstrip("=")


def _decode_cursor(value: str) -> dict[str, Any]:
    try:
        padded = value + "=" * (-len(value) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
        raw, supplied_signature = decoded[:-32], decoded[-32:]
        expected_signature = hmac.new(_cursor_secret(), raw, hashlib.sha256).digest()
        if not hmac.compare_digest(supplied_signature, expected_signature):
            raise ValueError("signature mismatch")
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("cursor is not an object")
        expires_at = datetime.fromisoformat(str(payload.get("expiresAt") or "").replace("Z", "+00:00"))
        if expires_at <= datetime.now(timezone.utc):
            raise HeadlessTableError("stale_cursor", "query cursor expired", status_code=409)
        return payload
    except HeadlessTableError:
        raise
    except Exception as exc:
        raise HeadlessTableError("invalid_tool_input", "invalid query cursor") from exc


def _column_keys(table: dict[str, Any]) -> list[str]:
    columns = table.get("columns") if isinstance(table.get("columns"), list) else []
    return [
        str(column.get("key"))
        for column in columns
        if isinstance(column, dict) and str(column.get("key") or "").strip()
    ]


def _validate_projection(requested: list[str], available: list[str], max_columns: int) -> list[str]:
    projection = list(dict.fromkeys(str(item).strip() for item in requested if str(item).strip()))
    if not projection:
        raise HeadlessTableError("invalid_tool_input", "columns must contain at least one column key")
    if len(projection) > max_columns:
        raise HeadlessTableError(
            "budget_exceeded",
            f"query requests {len(projection)} columns; maximum is {max_columns}",
            details={"requestedColumns": len(projection), "maxColumns": max_columns},
        )
    unknown = [key for key in projection if key not in available]
    if unknown:
        raise HeadlessTableError(
            "invalid_tool_input",
            "query references unknown columns",
            details={"unknownColumns": unknown},
        )
    return projection


def _compare(actual: Any, operator: str, expected: Any) -> bool:
    if operator == "eq":
        return actual == expected
    if operator == "neq":
        return actual != expected
    if operator == "is_null":
        return actual is None
    if operator == "not_null":
        return actual is not None
    if operator == "contains":
        return str(expected).casefold() in str(actual or "").casefold()
    if operator == "starts_with":
        return str(actual or "").casefold().startswith(str(expected).casefold())
    if operator == "ends_with":
        return str(actual or "").casefold().endswith(str(expected).casefold())
    if operator == "in":
        return isinstance(expected, list) and actual in expected
    try:
        if operator == "gt":
            return actual > expected
        if operator == "gte":
            return actual >= expected
        if operator == "lt":
            return actual < expected
        if operator == "lte":
            return actual <= expected
    except TypeError:
        return False
    return False


def _matches_filter(cells: dict[str, Any], node: dict[str, Any] | None, *, depth: int = 0) -> bool:
    if not node:
        return True
    if depth > 8:
        raise HeadlessTableError("invalid_tool_input", "filter nesting exceeds 8 levels")
    logical_op = str(node.get("op") or "").lower()
    if logical_op in {"and", "or"}:
        items = node.get("items")
        if not isinstance(items, list) or not items or len(items) > 20:
            raise HeadlessTableError("invalid_tool_input", "logical filters require 1 to 20 items")
        results = [
            _matches_filter(cells, item, depth=depth + 1)
            for item in items
            if isinstance(item, dict)
        ]
        if len(results) != len(items):
            raise HeadlessTableError("invalid_tool_input", "filter items must be objects")
        return all(results) if logical_op == "and" else any(results)
    if logical_op == "not":
        item = node.get("item")
        if not isinstance(item, dict):
            raise HeadlessTableError("invalid_tool_input", "not filter requires an item")
        return not _matches_filter(cells, item, depth=depth + 1)

    column = str(node.get("column") or "").strip()
    operator = str(node.get("operator") or "").lower()
    if not column or operator not in FILTER_OPERATORS:
        raise HeadlessTableError(
            "invalid_tool_input",
            "leaf filter requires a column and supported operator",
            details={"supportedOperators": sorted(FILTER_OPERATORS)},
        )
    return _compare(cells.get(column), operator, node.get("value"))


def _filter_column_refs(node: dict[str, Any] | None, *, depth: int = 0) -> set[str]:
    """Validate the filter shape once and return every referenced column."""
    if not node:
        return set()
    if depth > 8:
        raise HeadlessTableError("invalid_tool_input", "filter nesting exceeds 8 levels")
    logical_op = str(node.get("op") or "").lower()
    if logical_op in {"and", "or"}:
        items = node.get("items")
        if not isinstance(items, list) or not items or len(items) > 20:
            raise HeadlessTableError("invalid_tool_input", "logical filters require 1 to 20 items")
        if not all(isinstance(item, dict) for item in items):
            raise HeadlessTableError("invalid_tool_input", "filter items must be objects")
        return set().union(
            *(_filter_column_refs(item, depth=depth + 1) for item in items)
        )
    if logical_op == "not":
        item = node.get("item")
        if not isinstance(item, dict):
            raise HeadlessTableError("invalid_tool_input", "not filter requires an item")
        return _filter_column_refs(item, depth=depth + 1)

    column = str(node.get("column") or "").strip()
    operator = str(node.get("operator") or "").lower()
    if not column or operator not in FILTER_OPERATORS:
        raise HeadlessTableError(
            "invalid_tool_input",
            "leaf filter requires a column and supported operator",
            details={"supportedOperators": sorted(FILTER_OPERATORS)},
        )
    return {column}


def _sort_value(value: Any) -> tuple[int, Any]:
    if value is None:
        return 3, ""
    if isinstance(value, bool):
        return 0, int(value)
    if isinstance(value, (int, float)):
        return 0, value
    if isinstance(value, str):
        return 1, value.casefold()
    return 2, _canonical_json(value)


def _ordered_rows(rows: list[dict[str, Any]], order_by: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = list(rows)
    if len(order_by) > 3:
        raise HeadlessTableError("invalid_tool_input", "orderBy supports at most 3 columns")
    for item in reversed(order_by):
        if not isinstance(item, dict):
            raise HeadlessTableError("invalid_tool_input", "orderBy entries must be objects")
        column = str(item.get("column") or "").strip()
        direction = str(item.get("direction") or "asc").lower()
        if not column or direction not in {"asc", "desc"}:
            raise HeadlessTableError("invalid_tool_input", "orderBy requires column and asc/desc direction")
        ordered.sort(
            key=lambda row: _sort_value(
                (row.get("cells") if isinstance(row.get("cells"), dict) else {}).get(column)
            ),
            reverse=direction == "desc",
        )
    return ordered


def query_table_rows_v2(
    table_id: str,
    *,
    actor_user_id: str,
    tenant_id: str | None,
    workspace_id: str | None,
    columns: list[str],
    filter_spec: dict[str, Any] | None = None,
    order_by: list[dict[str, Any]] | None = None,
    page_size: int = DEFAULT_PAGE_SIZE,
    cursor: str | None = None,
    snapshot_version: int | None = None,
) -> dict[str, Any]:
    state, table = _state_and_table(table_id, actor_user_id)
    table = evaluate_table(table)
    current_version = int(table.get("version") or state.get("version") or 0)
    source = state.get("source") if isinstance(state.get("source"), dict) else {}
    effective_workspace_id = workspace_id or source.get("workspaceId")
    max_rows = _env_limit("AITABLE_HEADLESS_MAX_ROWS", DEFAULT_MAX_ROWS)
    max_columns = _env_limit("AITABLE_HEADLESS_MAX_COLUMNS", DEFAULT_MAX_COLUMNS)
    max_bytes = _env_limit("AITABLE_HEADLESS_MAX_BYTES", DEFAULT_MAX_BYTES)
    requested_page_size = int(page_size)
    if requested_page_size < 1:
        raise HeadlessTableError(
            "invalid_tool_input",
            "page_size must be at least 1",
        )
    effective_page_size = min(requested_page_size, max_rows)

    available_columns = _column_keys(table)
    projection = _validate_projection(columns, available_columns, max_columns)
    filter_columns = _filter_column_refs(filter_spec)
    unknown_filter_columns = sorted(filter_columns.difference(available_columns))
    if unknown_filter_columns:
        raise HeadlessTableError(
            "invalid_tool_input",
            "filter references unknown columns",
            details={"unknownColumns": unknown_filter_columns},
        )
    order_spec = deepcopy(order_by or [])
    order_columns = [str(item.get("column") or "") for item in order_spec if isinstance(item, dict)]
    unknown_order_columns = [key for key in order_columns if key not in available_columns]
    if unknown_order_columns:
        raise HeadlessTableError(
            "invalid_tool_input",
            "orderBy references unknown columns",
            details={"unknownColumns": unknown_order_columns},
        )

    query_hash = hashlib.sha256(
        _canonical_json(
            {"columns": projection, "filter": filter_spec or {}, "orderBy": order_spec}
        ).encode("utf-8")
    ).hexdigest()
    offset = 0
    if cursor:
        cursor_payload = _decode_cursor(cursor)
        expected = {
            "actorId": actor_user_id,
            "tenantId": tenant_id,
            "workspaceId": effective_workspace_id,
            "tableId": table_id,
            "queryHash": query_hash,
        }
        if any(cursor_payload.get(key) != value for key, value in expected.items()):
            raise HeadlessTableError("invalid_tool_input", "query cursor does not match this query")
        if int(cursor_payload.get("snapshotVersion") or -1) != current_version:
            raise HeadlessTableError("stale_cursor", "table changed after the query cursor was issued", status_code=409)
        offset = max(0, int(cursor_payload.get("offset") or 0))
    elif snapshot_version is not None and int(snapshot_version) != current_version:
        raise HeadlessTableError(
            "stale_context",
            "requested snapshotVersion is no longer current",
            status_code=409,
            details={"requestedVersion": snapshot_version, "currentVersion": current_version},
        )

    raw_rows = table.get("rows") if isinstance(table.get("rows"), list) else []
    filtered_rows = []
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        cells = row.get("cells") if isinstance(row.get("cells"), dict) else {}
        if _matches_filter(cells, filter_spec):
            filtered_rows.append(row)
    ordered_rows = _ordered_rows(filtered_rows, order_spec)

    response_rows: list[dict[str, Any]] = []
    candidate_rows = ordered_rows[offset : offset + effective_page_size]
    base_payload = {
        "tableId": table_id,
        "workspaceId": effective_workspace_id,
        "snapshotVersion": current_version,
        "columns": projection,
        "rows": [],
        "nextCursor": None,
        "truncated": False,
        "returnedRows": 0,
        "budget": {
            "maxRows": max_rows,
            "maxColumns": max_columns,
            "maxBytes": max_bytes,
            "effectivePageSize": effective_page_size,
        },
    }
    for row in candidate_rows:
        cells = row.get("cells") if isinstance(row.get("cells"), dict) else {}
        projected = {
            "id": str(row.get("id") or ""),
            "cells": {key: deepcopy(cells.get(key)) for key in projection},
        }
        trial = [*response_rows, projected]
        trial_payload = {**base_payload, "rows": trial, "returnedRows": len(trial)}
        if len(_canonical_json(trial_payload).encode("utf-8")) > max_bytes:
            break
        response_rows.append(projected)

    if candidate_rows and not response_rows:
        raise HeadlessTableError(
            "budget_exceeded",
            "the first projected row exceeds the response byte budget",
            details={"maxBytes": max_bytes},
        )

    while response_rows:
        next_offset = offset + len(response_rows)
        truncated = next_offset < len(ordered_rows)
        next_cursor = None
        if truncated:
            expires_at = datetime.now(timezone.utc) + timedelta(
                seconds=_env_limit(
                    "AITABLE_HEADLESS_CURSOR_TTL_SECONDS",
                    DEFAULT_CURSOR_TTL_SECONDS,
                )
            )
            next_cursor = _encode_cursor(
                {
                    "actorId": actor_user_id,
                    "tenantId": tenant_id,
                    "workspaceId": effective_workspace_id,
                    "tableId": table_id,
                    "snapshotVersion": current_version,
                    "queryHash": query_hash,
                    "offset": next_offset,
                    "expiresAt": expires_at.isoformat().replace("+00:00", "Z"),
                }
            )

        final_payload = {
            **base_payload,
            "rows": response_rows,
            "nextCursor": next_cursor,
            "truncated": truncated,
            "returnedRows": len(response_rows),
        }
        if len(_canonical_json(final_payload).encode("utf-8")) <= max_bytes:
            return final_payload
        response_rows.pop()

    if ordered_rows[offset:]:
        raise HeadlessTableError(
            "budget_exceeded",
            "the projected page and continuation cursor exceed the response byte budget",
            details={"maxBytes": max_bytes},
        )

    return {
        **base_payload,
        "rows": [],
        "nextCursor": None,
        "truncated": False,
        "returnedRows": 0,
    }


def aggregate_table_rows_v2(
    table_id: str,
    *,
    actor_user_id: str,
    workspace_id: str | None,
    aggregates: list[dict[str, Any]],
    group_by: list[str] | None = None,
    filter_spec: dict[str, Any] | None = None,
    snapshot_version: int | None = None,
) -> dict[str, Any]:
    """Compute bounded server-side aggregates without returning source rows."""
    state, table = _state_and_table(table_id, actor_user_id)
    table = evaluate_table(table)
    current_version = int(table.get("version") or state.get("version") or 0)
    if snapshot_version is not None and int(snapshot_version) != current_version:
        raise HeadlessTableError(
            "stale_context",
            "requested snapshotVersion is no longer current",
            status_code=409,
            details={"requestedVersion": snapshot_version, "currentVersion": current_version},
        )

    source = state.get("source") if isinstance(state.get("source"), dict) else {}
    effective_workspace_id = workspace_id or source.get("workspaceId")
    columns = table.get("columns") if isinstance(table.get("columns"), list) else []
    column_types = {
        str(column.get("key") or ""): str(column.get("type") or "text")
        for column in columns
        if isinstance(column, dict) and str(column.get("key") or "").strip()
    }
    available_columns = list(column_types)
    normalized_group_by = list(
        dict.fromkeys(str(key).strip() for key in (group_by or []) if str(key).strip())
    )
    if len(normalized_group_by) > 3:
        raise HeadlessTableError("invalid_tool_input", "group_by supports at most 3 columns")
    unknown_group_columns = [key for key in normalized_group_by if key not in column_types]
    if unknown_group_columns:
        raise HeadlessTableError(
            "invalid_tool_input",
            "group_by references unknown columns",
            details={"unknownColumns": unknown_group_columns},
        )
    if not aggregates or len(aggregates) > 20:
        raise HeadlessTableError(
            "invalid_tool_input",
            "aggregates must contain 1 to 20 entries",
        )

    normalized_aggregates: list[dict[str, Any]] = []
    aliases: set[str] = set()
    for index, aggregate in enumerate(aggregates):
        if not isinstance(aggregate, dict):
            raise HeadlessTableError(
                "invalid_tool_input",
                f"aggregates[{index}] must be an object",
            )
        function = str(aggregate.get("function") or "").strip().lower()
        column = str(aggregate.get("column") or "").strip() or None
        if function not in AGGREGATE_FUNCTIONS:
            raise HeadlessTableError(
                "invalid_tool_input",
                f"unsupported aggregate function: {function or '<empty>'}",
                details={"supportedFunctions": sorted(AGGREGATE_FUNCTIONS)},
            )
        if function != "count" and not column:
            raise HeadlessTableError(
                "invalid_tool_input",
                f"aggregate function {function} requires a column",
            )
        if column and column not in column_types:
            raise HeadlessTableError(
                "invalid_tool_input",
                "aggregate references unknown columns",
                details={"unknownColumns": [column]},
            )
        if function in NUMERIC_AGGREGATE_FUNCTIONS and column_types.get(column or "") != "number":
            raise HeadlessTableError(
                "invalid_tool_input",
                f"aggregate function {function} requires a numeric column",
                details={"column": column, "columnType": column_types.get(column or "")},
            )
        alias = str(
            aggregate.get("as")
            or aggregate.get("alias")
            or f"{function}_{column or 'rows'}"
        ).strip()
        if not alias or alias in aliases:
            raise HeadlessTableError(
                "invalid_tool_input",
                "aggregate aliases must be non-empty and unique",
            )
        aliases.add(alias)
        normalized_aggregates.append(
            {"column": column, "function": function, "as": alias}
        )

    filter_columns = _filter_column_refs(filter_spec)
    unknown_filter_columns = sorted(filter_columns.difference(available_columns))
    if unknown_filter_columns:
        raise HeadlessTableError(
            "invalid_tool_input",
            "filter references unknown columns",
            details={"unknownColumns": unknown_filter_columns},
        )

    raw_rows = table.get("rows") if isinstance(table.get("rows"), list) else []
    matched_rows: list[dict[str, Any]] = []
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        cells = row.get("cells") if isinstance(row.get("cells"), dict) else {}
        if _matches_filter(cells, filter_spec):
            matched_rows.append(cells)

    grouped: dict[str, dict[str, Any]] = {}
    if not normalized_group_by:
        grouped["{}"] = {"group": {}, "rows": matched_rows}
    else:
        for cells in matched_rows:
            group = {key: deepcopy(cells.get(key)) for key in normalized_group_by}
            group_key = _canonical_json(group)
            bucket = grouped.setdefault(group_key, {"group": group, "rows": []})
            bucket["rows"].append(cells)
    max_groups = _env_limit("AITABLE_HEADLESS_MAX_GROUPS", DEFAULT_MAX_ROWS)
    if len(grouped) > max_groups:
        raise HeadlessTableError(
            "budget_exceeded",
            "aggregate group count exceeds the configured budget",
            details={"groupCount": len(grouped), "maxGroups": max_groups},
        )

    result_groups: list[dict[str, Any]] = []
    for bucket in grouped.values():
        rows = bucket["rows"]
        values: dict[str, Any] = {}
        for aggregate in normalized_aggregates:
            function = aggregate["function"]
            column = aggregate["column"]
            alias = aggregate["as"]
            raw_values = [row.get(column) for row in rows] if column else []
            non_null_values = [value for value in raw_values if value is not None]
            if function == "count":
                result_value: Any = len(rows)
            elif function == "count_non_null":
                result_value = len(non_null_values)
            elif function == "count_distinct":
                result_value = len({_canonical_json(value) for value in non_null_values})
            elif function == "sum":
                numeric = [
                    value
                    for value in non_null_values
                    if isinstance(value, (int, float)) and not isinstance(value, bool)
                ]
                result_value = sum(numeric)
            elif function == "avg":
                numeric = [
                    value
                    for value in non_null_values
                    if isinstance(value, (int, float)) and not isinstance(value, bool)
                ]
                result_value = (sum(numeric) / len(numeric)) if numeric else None
            elif function == "min":
                result_value = min(non_null_values, key=_sort_value) if non_null_values else None
            else:
                result_value = max(non_null_values, key=_sort_value) if non_null_values else None
            values[alias] = result_value
        result_groups.append({"group": bucket["group"], "values": values})

    payload = {
        "tableId": table_id,
        "workspaceId": effective_workspace_id,
        "snapshotVersion": current_version,
        "groupBy": normalized_group_by,
        "aggregates": normalized_aggregates,
        "matchedRows": len(matched_rows),
        "groupCount": len(result_groups),
        "groups": result_groups,
        "budget": {"maxGroups": max_groups, "maxAggregates": 20},
    }
    max_bytes = _env_limit("AITABLE_HEADLESS_MAX_BYTES", DEFAULT_MAX_BYTES)
    encoded_size = len(_canonical_json(payload).encode("utf-8"))
    if encoded_size > max_bytes:
        raise HeadlessTableError(
            "budget_exceeded",
            "aggregate response exceeds the configured byte budget",
            details={"sizeBytes": encoded_size, "maxBytes": max_bytes},
        )
    return payload
