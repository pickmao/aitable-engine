from __future__ import annotations

from typing import Any


class TableCommandResultV2:
    """Protocol-neutral result returned by table application capabilities."""

    def __init__(
        self,
        ok: bool,
        type: str = "table",
        *,
        table_id: str | None = None,
        table: dict[str, Any] | None = None,
        tables: list[dict[str, Any]] | None = None,
        history: list[dict[str, Any]] | None = None,
        preview: dict[str, Any] | None = None,
        preview_ref: dict[str, Any] | None = None,
        applied_tx: dict[str, Any] | None = None,
        extra: dict[str, Any] | None = None,
        content: str = "",
        current_version: int | None = None,
        workspace_id: str | None = None,
        conversation_id: str | None = None,
        error: dict[str, Any] | None = None,
    ):
        self.ok = ok
        self.type = type
        self.table_id = table_id
        self.table = table
        self.tables = tables
        self.history = history
        self.preview = preview
        self.preview_ref = preview_ref
        self.applied_tx = applied_tx
        self.extra = extra or {}
        self.content = content
        self.current_version = current_version
        self.workspace_id = workspace_id
        self.conversation_id = conversation_id
        self.error = error or {}
