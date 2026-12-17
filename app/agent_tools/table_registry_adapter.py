from __future__ import annotations

import hashlib
import re
from typing import Any

from app.capabilities import CapabilityContext
from app.capabilities.result_serialization import serialize_table_command_result
from app.capabilities.results import TableCommandResultV2
from app.gateway import CapabilityGateway


SUMMARY_TABLE_COLUMNS = [
    {"key": "source_table", "title": "来源表", "type": "text"},
    {"key": "metric", "title": "指标", "type": "text"},
    {"key": "value", "title": "数值", "type": "number"},
    {"key": "period", "title": "周期", "type": "text"},
    {"key": "notes", "title": "备注", "type": "text"},
]


def _safe_key(value: str, fallback: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_]+", "_", value.strip().lower()).strip("_")
    if not normalized:
        normalized = fallback
    if normalized[0].isdigit():
        normalized = f"col_{normalized}"
    return normalized


def _build_table_document(
    *,
    name: str,
    description: str | None = None,
    columns: list[dict[str, Any]] | None = None,
    rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    normalized_columns: list[dict[str, Any]] = []
    column_order: list[str] = []
    seen_keys: set[str] = set()
    for index, raw_column in enumerate(columns or []):
        key = _safe_key(str(raw_column.get("key") or raw_column.get("title") or ""), f"column_{index + 1}")
        if key in seen_keys:
            key = f"{key}_{index + 1}"
        seen_keys.add(key)
        column_id = str(raw_column.get("id") or f"col_{index + 1:03d}")
        normalized_columns.append(
            {
                "id": column_id,
                "key": key,
                "title": str(raw_column.get("title") or key),
                "type": str(raw_column.get("type") or "text"),
            }
        )
        column_order.append(column_id)

    normalized_rows: list[dict[str, Any]] = []
    valid_keys = {column["key"] for column in normalized_columns}
    for index, raw_row in enumerate(rows or []):
        raw_cells = raw_row.get("cells", raw_row) if isinstance(raw_row, dict) else {}
        cells = {
            str(key): value
            for key, value in (raw_cells or {}).items()
            if str(key) in valid_keys
        }
        normalized_rows.append(
            {
                "id": str(raw_row.get("id") or f"row_{index + 1:03d}") if isinstance(raw_row, dict) else f"row_{index + 1:03d}",
                "cells": cells,
            }
        )

    return {
        "meta": {
            "version": "tablespec.v2",
            "name": name,
            "description": description or "",
            "locale": "zh-CN",
        },
        "columns": normalized_columns,
        "columnOrder": column_order,
        "rows": normalized_rows,
        "summaries": [],
        "version": 1,
    }


class TableRegistryAdapter:
    """Agent-safe workspace/table registry tools for v2 tables."""

    def __init__(
        self,
        *,
        actor_user_id: str,
        workspace_id: str | None = None,
        conversation_id: str | None = None,
        request_id: str | None = None,
    ):
        self.actor_user_id = actor_user_id
        self.workspace_id = workspace_id
        self.conversation_id = conversation_id
        self.request_id = request_id
        self._create_call_index = 0
        self.capabilities = CapabilityGateway(
            CapabilityContext(
                actor_user_id=actor_user_id,
                workspace_id=workspace_id,
                conversation_id=conversation_id,
            ),
        ).tables

    def _pack(self, skill_name: str, result: TableCommandResultV2) -> dict[str, Any]:
        payload = serialize_table_command_result(result)
        return {
            "ok": result.ok,
            "skill": skill_name,
            "data": payload if result.ok else None,
            "error": None if result.ok else payload.get("error", {}),
        }

    def list_tables(self, *, query: str | None = None, limit: int = 20) -> dict[str, Any]:
        result = self.capabilities.list_tables(
            query=query,
            limit=limit,
        )
        return self._pack("list_tables", result)

    def create_table(
        self,
        *,
        name: str,
        description: str | None = None,
        columns: list[dict[str, Any]] | None = None,
        rows: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        idempotent_table_id = None
        existing_result = None
        create_call_index = self._create_call_index
        self._create_call_index += 1
        if self.request_id:
            idempotency_scope = "|".join(
                [
                    self.actor_user_id,
                    self.workspace_id or "",
                    self.conversation_id or "",
                    self.request_id,
                    str(create_call_index),
                ]
            )
            digest = hashlib.sha256(idempotency_scope.encode("utf-8")).hexdigest()[:20]
            idempotent_table_id = f"tbl_agent_{digest}"
            candidate = self.capabilities.get_table(idempotent_table_id)
            if candidate.ok:
                existing_result = candidate

        table = _build_table_document(
            name=name,
            description=description,
            columns=columns or SUMMARY_TABLE_COLUMNS,
            rows=rows or [],
        )
        result = existing_result or self.capabilities.bootstrap(
            table=table,
            table_id=idempotent_table_id,
            source_metadata={
                "agentIdempotency": {
                    "requestId": self.request_id,
                    "createCallIndex": create_call_index,
                    "operation": "create_table",
                }
            }
            if self.request_id
            else None,
        )
        packed = self._pack("create_table", result)
        if isinstance(packed.get("data"), dict):
            packed["data"]["idempotentReplay"] = existing_result is not None
        if result.ok:
            result_table = result.table or {}
            result_meta = (
                result_table.get("meta", {})
                if isinstance(result_table.get("meta"), dict)
                else {}
            )
            result_table_name = str(result_meta.get("name") or name)
            switched = self.capabilities.switch_table(
                result.table_id or "",
                workspace_id=result.workspace_id or self.workspace_id,
            )
            packed["event"] = {
                "type": "table_created",
                "tableId": result.table_id,
                "tableName": result_table_name,
                "workspaceId": result.workspace_id,
                "conversationId": switched.conversation_id,
                "shouldSwitch": True,
            }
        return packed

    def switch_table(self, *, table_id: str) -> dict[str, Any]:
        result = self.capabilities.switch_table(
            table_id,
        )
        if not result.ok:
            return self._pack("switch_table", result)
        table = result.table or {}
        meta = table.get("meta", {}) if isinstance(table.get("meta"), dict) else {}
        table_name = str(meta.get("name") or table_id)
        return {
            "ok": True,
            "skill": "switch_table",
            "data": {
                "ok": True,
                "type": "table_event",
                "content": "switch table",
                "tableId": table_id,
                "tableName": table_name,
                "workspaceId": result.workspace_id,
                "conversationId": result.conversation_id,
            },
            "error": None,
            "event": {
                "type": "switch_table",
                "tableId": table_id,
                "tableName": table_name,
                "workspaceId": result.workspace_id,
                "conversationId": result.conversation_id,
            },
        }
