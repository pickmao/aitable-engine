from __future__ import annotations

from typing import Any


class TableApiTargetResolverMixin:
    def _column_key_from_ref(
                self,
                table_context: dict[str, Any] | None,
                *,
                column_id: Any = None,
                column_index: Any = None,
            ) -> str | None:
                if table_context is None:
                    return None

                if column_id is not None:
                    column = table_context["column_by_id"].get(str(column_id))
                    if isinstance(column, dict):
                        key = column.get("key")
                        if key:
                            return str(key)

                if column_index is not None:
                    try:
                        index = int(column_index)
                    except (TypeError, ValueError):
                        return None
                    ordered_ids = table_context.get("column_order", [])
                    columns = table_context.get("columns", [])
                    if 0 <= index < len(ordered_ids):
                        column = table_context["column_by_id"].get(str(ordered_ids[index]))
                        if isinstance(column, dict) and column.get("key"):
                            return str(column["key"])
                    if 0 <= index < len(columns):
                        column = columns[index]
                        if isinstance(column, dict) and column.get("key"):
                            return str(column["key"])
                return None

    def _normalize_target_like(self, raw: Any) -> dict[str, Any] | None:
                if not isinstance(raw, dict):
                    return None
                if raw.get("by") in {"id", "index"} and "value" in raw:
                    return {"by": raw.get("by"), "value": raw.get("value")}
                if "rowId" in raw:
                    return {"by": "id", "value": raw.get("rowId")}
                if "row_id" in raw:
                    return {"by": "id", "value": raw.get("row_id")}
                if "rowIndex" in raw:
                    return {"by": "index", "value": raw.get("rowIndex")}
                if "row_index" in raw:
                    return {"by": "index", "value": raw.get("row_index")}
                return None

    def _normalize_column_target_like(self, raw: Any) -> dict[str, Any] | None:
                if isinstance(raw, dict):
                    if raw.get("by") in {"id", "index"} and "value" in raw:
                        return {"by": raw.get("by"), "value": raw.get("value")}
                    if "columnId" in raw:
                        return {"by": "id", "value": raw.get("columnId")}
                    if "column_id" in raw:
                        return {"by": "id", "value": raw.get("column_id")}
                    if "columnIndex" in raw:
                        return {"by": "index", "value": raw.get("columnIndex")}
                    if "column_index" in raw:
                        return {"by": "index", "value": raw.get("column_index")}
                return None

    def _normalize_column_target_for_context(
                self,
                raw: Any,
                table_context: dict[str, Any] | None,
            ) -> dict[str, Any] | None:
                normalized = self._normalize_column_target_like(raw)
                if normalized is not None:
                    return normalized
                if table_context is None:
                    return None

                columns = [
                    column
                    for column in table_context.get("columns", [])
                    if isinstance(column, dict)
                ]

                if isinstance(raw, str):
                    reference_type = "key_or_title"
                    reference_value = raw
                elif isinstance(raw, dict) and "value" in raw:
                    reference_type = str(raw.get("by") or "").strip().lower()
                    reference_value = raw.get("value")
                else:
                    return None

                if reference_value is None:
                    return None
                reference_text = str(reference_value)

                if reference_type == "key":
                    matches = [
                        column for column in columns
                        if str(column.get("key") or "") == reference_text
                    ]
                elif reference_type in {"title", "name"}:
                    matches = [
                        column for column in columns
                        if str(column.get("title") or "") == reference_text
                    ]
                elif reference_type in {"key_or_title", ""}:
                    matches = [
                        column for column in columns
                        if reference_text in {
                            str(column.get("key") or ""),
                            str(column.get("title") or ""),
                        }
                    ]
                else:
                    return None

                if len(matches) != 1 or not matches[0].get("id"):
                    return None
                return {"by": "id", "value": str(matches[0]["id"])}

    def _column_id_from_target(
                self,
                table_context: dict[str, Any] | None,
                target: dict[str, Any] | None,
            ) -> str | None:
                if table_context is None or not isinstance(target, dict):
                    return None
                by = target.get("by")
                value = target.get("value")
                if by == "id" and value is not None:
                    return str(value)
                if by == "index":
                    try:
                        index = int(value)
                    except (TypeError, ValueError):
                        return None
                    ordered_ids = table_context.get("column_order", [])
                    if 0 <= index < len(ordered_ids):
                        return str(ordered_ids[index])
                return None

    def _row_id_from_target(
                self,
                table_context: dict[str, Any] | None,
                target: dict[str, Any] | None,
            ) -> str | None:
                if table_context is None or not isinstance(target, dict):
                    return None
                by = target.get("by")
                value = target.get("value")
                if by == "id" and value is not None:
                    return str(value)
                if by == "index":
                    try:
                        index = int(value)
                    except (TypeError, ValueError):
                        return None
                    rows = table_context.get("rows", [])
                    if 0 <= index < len(rows):
                        row = rows[index]
                        if isinstance(row, dict) and row.get("id"):
                            return str(row["id"])
                return None

    def _normalize_row_cells_payload(
                self,
                raw_cells: Any,
                table_context: dict[str, Any] | None,
            ) -> dict[str, Any] | None:
                if isinstance(raw_cells, dict):
                    return raw_cells
                if not isinstance(raw_cells, list):
                    return None

                normalized: dict[str, Any] = {}
                for item in raw_cells:
                    if not isinstance(item, dict):
                        continue
                    column_key = (
                        item.get("column_key")
                        or self._column_key_from_ref(
                            table_context,
                            column_id=item.get("columnId") or item.get("column_id"),
                            column_index=item.get("columnIndex") or item.get("column_index"),
                        )
                    )
                    if not column_key:
                        continue
                    normalized[str(column_key)] = item.get("value")
                return normalized
