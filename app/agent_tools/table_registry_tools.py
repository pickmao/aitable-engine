from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field, field_validator

from .table_registry_adapter import TableRegistryAdapter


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


class ListTablesInput(BaseModel):
    query: str | None = Field(default=None, description="Optional table name search query.")
    limit: int = Field(default=20, description="Maximum number of tables to return.")


class CreateTableInput(BaseModel):
    name: str = Field(description="Human-readable table name.")
    description: str | None = Field(default=None, description="Optional table description.")
    columns: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Column definitions with key, title, and type.",
    )
    rows: list[dict[str, Any]] | None = Field(
        default=None,
        description=(
            "Optional initial rows. For business/log/tracking tables, include 3-8 realistic "
            "starter rows unless the user explicitly requested an empty table or headers only."
        ),
    )

    @field_validator("columns", "rows", mode="before")
    @classmethod
    def parse_json_list(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError:
                return value
            return parsed
        return value


class SwitchTableInput(BaseModel):
    table_id: str = Field(description="Target v2 table id.")


def build_langchain_table_registry_tools(adapter: TableRegistryAdapter) -> list[BaseTool]:
    return [
        StructuredTool.from_function(
            name="list_tables",
            description=(
                "List or search tables visible to the current user. "
                "Use before switching tables or resolving table names in multi-table requests."
            ),
            func=adapter.list_tables,
            args_schema=ListTablesInput,
            handle_validation_error=_structured_validation_error,
        ),
        StructuredTool.from_function(
            name="create_table",
            description=(
                "Create a new table with the provided schema and optional initial rows. "
                "Use when the user asks to create or新建 a table. "
                "For business/log/tracking tables, include 3-8 realistic editable starter rows "
                "unless the user explicitly asks for an empty table, blank template, or headers only."
            ),
            func=adapter.create_table,
            args_schema=CreateTableInput,
            handle_validation_error=_structured_validation_error,
        ),
        StructuredTool.from_function(
            name="switch_table",
            description=(
                "Return an event asking the frontend to switch to an existing table. "
                "Use after list_tables resolves the user's requested table."
            ),
            func=adapter.switch_table,
            args_schema=SwitchTableInput,
            handle_validation_error=_structured_validation_error,
        ),
    ]
