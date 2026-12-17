from __future__ import annotations

from typing import Any

from app.capabilities import CapabilityContext
from app.capabilities.result_serialization import serialize_table_command_result
from app.capabilities.results import TableCommandResultV2
from app.agent_tools.table_api_normalization import (
    AGENT_OP_ALIASES,
    SUPPORTED_AGENT_OPS,
    TableApiNormalizationMixin,
)
from app.agent_tools.table_api_targets import TableApiTargetResolverMixin
from app.gateway import CapabilityGateway


class TableApiAdapter(TableApiTargetResolverMixin, TableApiNormalizationMixin):
    """Local adapter that exposes v2 table engine capabilities as agent-safe calls."""

    def __init__(self, *, actor_user_id: str):
        self.actor_user_id = actor_user_id
        gateway = CapabilityGateway(
            CapabilityContext(actor_user_id=actor_user_id),
        )
        self.capabilities = gateway.tables
        self.change_set_capabilities = gateway.change_sets

    def _pack(self, skill_name: str, result: TableCommandResultV2) -> dict[str, Any]:
        payload = serialize_table_command_result(result)
        return {
            "ok": result.ok,
            "skill": skill_name,
            "data": payload if result.ok else None,
            "error": None if result.ok else payload.get("error", {}),
        }

    def _pack_error(
        self,
        skill_name: str,
        *,
        message: str,
        error_type: str,
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        result = TableCommandResultV2(
            ok=False,
            type="error",
            content=message,
            error={
                "type": error_type,
                "message": message,
                "statusCode": 400,
                "detail": detail or {},
            },
        )
        return self._pack(skill_name, result)

    def _load_table_context(self, table_id: str) -> dict[str, Any] | None:
        result = self.capabilities.get_table(table_id)
        if not result.ok or not isinstance(result.table, dict):
            return None
        table = result.table
        columns = table.get("columns", [])
        column_order = table.get("columnOrder", [])
        rows = table.get("rows", [])
        return {
            "table": table,
            "columns": columns,
            "column_order": column_order,
            "rows": rows,
            "column_by_id": {
                column.get("id"): column
                for column in columns
                if isinstance(column, dict) and column.get("id")
            },
        }













    def get_table_summary(self, *, table_id: str) -> dict[str, Any]:
        result = self.capabilities.get_preview_summary(table_id)
        return self._pack("get_table_summary", result)

    def get_table_window(
        self,
        *,
        table_id: str,
        start_row: int = 0,
        end_row: int = 19,
        start_col: int = 0,
        end_col: int = 7,
        include_raw: bool = False,
        include_style: bool = False,
    ) -> dict[str, Any]:
        result = self.capabilities.get_preview_window(
            table_id,
            start_row=start_row,
            end_row=end_row,
            start_col=start_col,
            end_col=end_col,
            include_raw=include_raw,
            include_style=include_style,
        )
        return self._pack("get_table_window", result)

    def preview_table_change(
        self,
        *,
        table_id: str,
        ops: list[dict[str, Any]],
        base_version: int | None = None,
        read_set: list[str] | None = None,
        tx_id: str | None = None,
        meta: dict[str, Any] | None = None,
        preview_id: str | None = None,  # noqa: ARG002
    ) -> dict[str, Any]:
        normalized_ops, error_payload = self._normalize_ops(
            skill_name="preview_table_change",
            table_id=table_id,
            ops=ops,
        )
        if error_payload:
            return error_payload
        result = self.capabilities.preview_transaction(
            table_id,
            ops=normalized_ops,
            tx_id=tx_id,
            base_version=base_version,
            read_set=read_set,
            meta=meta,
        )
        packed = self._pack("preview_table_change", result)
        return packed

    def apply_table_change(
        self,
        *,
        table_id: str,
        ops: list[dict[str, Any]],
        base_version: int | None = None,
        read_set: list[str] | None = None,
        tx_id: str | None = None,
        meta: dict[str, Any] | None = None,
        preview_id: str | None = None,
    ) -> dict[str, Any]:
        normalized_ops, error_payload = self._normalize_ops(
            skill_name="apply_table_change",
            table_id=table_id,
            ops=ops,
        )
        if error_payload:
            return error_payload
        result = self.capabilities.apply_transaction(
            table_id,
            ops=normalized_ops,
            tx_id=tx_id,
            base_version=base_version,
            read_set=read_set,
            meta=meta,
            preview_id=preview_id,
        )
        return self._pack("apply_table_change", result)

    def undo_table_change(self, *, table_id: str, tx_id: str | None = None) -> dict[str, Any]:
        result = self.change_set_capabilities.create_undo(
            table_id,
            tx_id=tx_id,
            approval_mode="manual",
        )
        return self._pack("undo_table_change", result)
