from __future__ import annotations

from typing import Any

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from .table_api_adapter import TableApiAdapter


def _structured_validation_error(exc: Exception) -> dict[str, Any]:
    errors = getattr(exc, "errors", lambda: [])()
    fields = sorted(
        {
            ".".join(str(part) for part in item.get("loc", ()))
            for item in errors
            if isinstance(item, dict) and item.get("loc")
        }
    )
    field_text = ", ".join(fields) or "unknown"
    return {
        "ok": False,
        "error": {
            "type": "tool_input_validation",
            "message": f"Tool input validation failed for fields: {field_text}.",
            "detail": {"errors": errors},
        },
    }


class GetTableSummaryInput(BaseModel):
    table_id: str = Field(description="Target table id.")


class GetTableWindowInput(BaseModel):
    table_id: str = Field(description="Target table id.")
    start_row: int = Field(default=0, description="Zero-based start row index.")
    end_row: int = Field(default=19, description="Zero-based end row index.")
    start_col: int = Field(default=0, description="Zero-based start column index.")
    end_col: int = Field(default=7, description="Zero-based end column index.")
    include_raw: bool = Field(default=False, description="Include raw values when true.")
    include_style: bool = Field(default=False, description="Include style payloads when true.")


class TableChangeInput(BaseModel):
    table_id: str = Field(description="Target table id.")
    ops: list[dict[str, Any]] = Field(
        description=(
            "Transaction operations. Allowed op values: "
            "update_cell, batch_update, add_row, delete_row, move_row, resize_row, "
            "add_column, delete_column, move_column, resize_column, merge_cells, unmerge_cells."
        )
    )
    base_version: int | None = Field(default=None, description="Base document version.")
    read_set: list[str] | None = Field(default=None, description="Optional read set.")
    tx_id: str | None = Field(default=None, description="Optional transaction id.")
    meta: dict[str, Any] | None = Field(default=None, description="Optional transaction metadata.")
    preview_id: str | None = Field(
        default=None,
        description="Preview id to validate when applying a previously generated preview.",
    )


class UndoTableChangeInput(BaseModel):
    table_id: str = Field(description="Target table id.")
    tx_id: str | None = Field(default=None, description="Optional undo transaction id.")


def build_langchain_table_tools(
    adapter: TableApiAdapter,
    *,
    include_apply_tool: bool = True,
) -> list[BaseTool]:
    tools: list[BaseTool] = [
        StructuredTool.from_function(
            name="get_table_summary",
            description="Read the summary preview for one table. Use for row/column counts, current version, and editability.",
            func=adapter.get_table_summary,
            args_schema=GetTableSummaryInput,
            handle_validation_error=_structured_validation_error,
        ),
        StructuredTool.from_function(
            name="get_table_window",
            description="Read one window preview from a table. Use for local table inspection before planning changes.",
            func=adapter.get_table_window,
            args_schema=GetTableWindowInput,
            handle_validation_error=_structured_validation_error,
        ),
        StructuredTool.from_function(
            name="preview_table_change",
            description=(
                "Preview a table transaction without persisting it. "
                "Use before apply_table_change. "
                "Only use these exact ops: update_cell, batch_update, add_row, delete_row, move_row, "
                "resize_row, add_column, delete_column, move_column, resize_column, merge_cells, unmerge_cells. "
                "Preferred shapes: update_cell uses target + column_key; "
                "add_row uses cells{}; delete_row/delete_column use target; "
                "move_row/move_column use target + after/before; "
                "add_column uses column{key,title,type} plus position=end or after/before; "
                "merge_cells uses row_ids + column_keys and unmerge_cells uses merge_id."
            ),
            func=adapter.preview_table_change,
            args_schema=TableChangeInput,
            handle_validation_error=_structured_validation_error,
        ),
        StructuredTool.from_function(
            name="undo_table_change",
            description=(
                "Create a reviewable ChangeSet that proposes undoing the latest change. "
                "This does not write until a user approves the ChangeSet."
            ),
            func=adapter.undo_table_change,
            args_schema=UndoTableChangeInput,
            handle_validation_error=_structured_validation_error,
        ),
    ]
    if include_apply_tool:
        tools.insert(
            3,
            StructuredTool.from_function(
                name="apply_table_change",
                description=(
                    "Persist one table transaction after confirmation. "
                    "Only use these exact ops: update_cell, batch_update, add_row, delete_row, move_row, "
                    "resize_row, add_column, delete_column, move_column, resize_column, merge_cells, unmerge_cells. "
                    "Preferred shapes: update_cell uses target + column_key; "
                    "add_row uses cells{}; delete_row/delete_column use target; "
                    "move_row/move_column use target + after/before; "
                    "add_column uses column{key,title,type} plus position=end or after/before; "
                    "merge_cells uses row_ids + column_keys and unmerge_cells uses merge_id."
                ),
                func=adapter.apply_table_change,
                args_schema=TableChangeInput,
                handle_validation_error=_structured_validation_error,
            ),
        )
    return tools


def build_table_tool_map(
    adapter: TableApiAdapter,
    *,
    include_apply_tool: bool = True,
) -> dict[str, BaseTool]:
    return {
        tool.name: tool
        for tool in build_langchain_table_tools(
            adapter,
            include_apply_tool=include_apply_tool,
        )
    }
