from __future__ import annotations

from typing import Any


SUPPORTED_AGENT_OPS = {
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
}

AGENT_OP_ALIASES = {
    "set_cell": "update_cell",
    "edit_cell": "update_cell",
    "update_cells": "batch_update",
    "set_cells": "batch_update",
    "append_row": "add_row",
    "insert_row": "add_row",
    "remove_row": "delete_row",
    "reorder_row": "move_row",
    "set_row_height": "resize_row",
    "append_column": "add_column",
    "insert_column": "add_column",
    "remove_column": "delete_column",
    "reorder_column": "move_column",
    "set_column_width": "resize_column",
    "merge": "merge_cells",
    "merge_range": "merge_cells",
    "unmerge": "unmerge_cells",
    "unmerge_range": "unmerge_cells",
    "split_cells": "unmerge_cells",
}


class TableApiNormalizationMixin:






    def _normalize_update_payload(
            self,
            raw_update: Any,
            table_context: dict[str, Any] | None,
        ) -> dict[str, Any] | None:
            if not isinstance(raw_update, dict):
                return None

            normalized = dict(raw_update)
            target = self._normalize_target_like(raw_update.get("target"))
            if target is None:
                target = self._normalize_target_like(raw_update)
            if target is not None:
                normalized["target"] = target

            column_key = raw_update.get("column_key")
            if not column_key:
                column_key = self._column_key_from_ref(
                    table_context,
                    column_id=raw_update.get("columnId") or raw_update.get("column_id"),
                    column_index=raw_update.get("columnIndex") or raw_update.get("column_index"),
                )
            if not column_key and isinstance(raw_update.get("target"), dict):
                column_key = self._column_key_from_ref(
                    table_context,
                    column_id=raw_update["target"].get("columnId") or raw_update["target"].get("column_id"),
                    column_index=raw_update["target"].get("columnIndex") or raw_update["target"].get("column_index"),
                )
            if column_key:
                normalized["column_key"] = column_key

            for transient_key in (
                "rowId",
                "row_id",
                "rowIndex",
                "row_index",
                "columnId",
                "column_id",
                "columnIndex",
                "column_index",
            ):
                normalized.pop(transient_key, None)
            return normalized

    def _normalize_move_column_payload(
            self,
            raw_op: dict[str, Any],
            table_context: dict[str, Any] | None,
        ) -> dict[str, Any]:
            normalized = dict(raw_op)

            target = self._normalize_column_target_like(raw_op.get("target"))
            if target is None:
                target = self._normalize_column_target_like(raw_op)
            if target is not None:
                normalized["target"] = target

            if table_context is not None:
                ordered_ids = [str(column_id) for column_id in table_context.get("column_order", [])]
                target_column_id = self._column_id_from_target(table_context, target)
                if target_column_id in ordered_ids:
                    remaining_ids = [column_id for column_id in ordered_ids if column_id != target_column_id]

                    after_target = self._normalize_column_target_like(raw_op.get("after"))
                    before_target = self._normalize_column_target_like(raw_op.get("before"))

                    if after_target is None and before_target is None:
                        raw_index = (
                            raw_op.get("targetIndex")
                            if raw_op.get("targetIndex") is not None
                            else raw_op.get("toIndex")
                            if raw_op.get("toIndex") is not None
                            else raw_op.get("position")
                            if raw_op.get("position") is not None
                            else raw_op.get("to")
                            if raw_op.get("to") is not None
                            else None
                        )
                        if isinstance(raw_op.get("target"), int):
                            raw_index = raw_op.get("target")
                        if raw_index is not None:
                            try:
                                final_index = int(raw_index)
                            except (TypeError, ValueError):
                                final_index = None
                            if final_index is not None:
                                if final_index <= 0 and remaining_ids:
                                    before_target = {"by": "id", "value": remaining_ids[0]}
                                elif final_index >= len(remaining_ids) and remaining_ids:
                                    after_target = {"by": "id", "value": remaining_ids[-1]}
                                elif 0 < final_index < len(remaining_ids):
                                    before_target = {"by": "id", "value": remaining_ids[final_index]}

                    if after_target is None and raw_op.get("targetColumnId") is not None:
                        after_target = {"by": "id", "value": raw_op.get("targetColumnId")}
                    if after_target is None and raw_op.get("target_column_id") is not None:
                        after_target = {"by": "id", "value": raw_op.get("target_column_id")}

                    if after_target is not None:
                        normalized["after"] = after_target
                    if before_target is not None:
                        normalized["before"] = before_target

            for transient_key in (
                "columnId",
                "column_id",
                "columnIndex",
                "column_index",
                "fromIndex",
                "targetIndex",
                "targetColumnId",
                "target_column_id",
                "toIndex",
                "position",
                "to",
                "from",
            ):
                normalized.pop(transient_key, None)

            return normalized

    def _normalize_move_row_payload(
            self,
            raw_op: dict[str, Any],
            table_context: dict[str, Any] | None,
        ) -> dict[str, Any]:
            normalized = dict(raw_op)

            target = self._normalize_target_like(raw_op.get("target"))
            if target is None:
                target = self._normalize_target_like(raw_op)
            if target is not None:
                normalized["target"] = target

            if table_context is not None:
                rows = table_context.get("rows", [])
                ordered_ids = [str(row.get("id")) for row in rows if isinstance(row, dict) and row.get("id")]
                target_row_id = self._row_id_from_target(table_context, target)
                if target_row_id in ordered_ids:
                    remaining_ids = [row_id for row_id in ordered_ids if row_id != target_row_id]

                    after_target = self._normalize_target_like(raw_op.get("after"))
                    before_target = self._normalize_target_like(raw_op.get("before"))

                    if after_target is None and before_target is None:
                        raw_index = (
                            raw_op.get("targetIndex")
                            if raw_op.get("targetIndex") is not None
                            else raw_op.get("toIndex")
                            if raw_op.get("toIndex") is not None
                            else raw_op.get("position")
                            if raw_op.get("position") is not None
                            else raw_op.get("to")
                            if raw_op.get("to") is not None
                            else None
                        )
                        if isinstance(raw_op.get("target"), int):
                            raw_index = raw_op.get("target")
                        if raw_index is not None:
                            try:
                                final_index = int(raw_index)
                            except (TypeError, ValueError):
                                final_index = None
                            if final_index is not None:
                                if final_index <= 0 and remaining_ids:
                                    before_target = {"by": "id", "value": remaining_ids[0]}
                                elif final_index >= len(remaining_ids) and remaining_ids:
                                    after_target = {"by": "id", "value": remaining_ids[-1]}
                                elif 0 < final_index < len(remaining_ids):
                                    before_target = {"by": "id", "value": remaining_ids[final_index]}

                    if after_target is not None:
                        normalized["after"] = after_target
                    if before_target is not None:
                        normalized["before"] = before_target

            for transient_key in (
                "rowId",
                "row_id",
                "rowIndex",
                "row_index",
                "fromIndex",
                "targetIndex",
                "toIndex",
                "position",
                "to",
                "from",
            ):
                normalized.pop(transient_key, None)

            return normalized

    def _normalize_add_column_payload(
            self,
            raw_op: dict[str, Any],
            table_context: dict[str, Any] | None,
        ) -> dict[str, Any]:
            normalized = dict(raw_op)

            if not isinstance(normalized.get("column"), dict):
                column_key = (
                    normalized.get("key")
                    or normalized.get("columnKey")
                    or normalized.get("column_key")
                    or normalized.get("column_name")
                    or normalized.get("name")
                )
                column_type = (
                    normalized.get("type")
                    or normalized.get("columnType")
                    or normalized.get("column_type")
                    or "text"
                )
                column_title = normalized.get("title") or normalized.get("label") or column_key
                if column_key and column_type:
                    normalized["column"] = {
                        "key": str(column_key),
                        "type": str(column_type),
                        "title": str(column_title),
                    }

            raw_position = normalized.get("position")
            after_target = self._normalize_column_target_for_context(
                normalized.get("after"),
                table_context,
            )
            before_target = self._normalize_column_target_for_context(
                normalized.get("before"),
                table_context,
            )

            if isinstance(raw_position, dict):
                if after_target is None:
                    after_target = self._normalize_column_target_for_context(
                        raw_position.get("after"),
                        table_context,
                    )
                if before_target is None:
                    before_target = self._normalize_column_target_for_context(
                        raw_position.get("before"),
                        table_context,
                    )

            if after_target is not None:
                normalized["after"] = after_target
            if before_target is not None:
                normalized["before"] = before_target

            position = (
                str(raw_position).strip().lower()
                if isinstance(raw_position, str)
                else ""
            )
            if (
                table_context is not None
                and position
                and after_target is None
                and before_target is None
            ):
                ordered_ids = [str(column_id) for column_id in table_context.get("column_order", [])]
                if position in {"end", "last"} and ordered_ids:
                    normalized["after"] = {"by": "id", "value": ordered_ids[-1]}
                elif position in {"start", "first", "beginning"} and ordered_ids:
                    normalized["before"] = {"by": "id", "value": ordered_ids[0]}

            for transient_key in (
                "key",
                "type",
                "title",
                "label",
                "name",
                "columnKey",
                "column_key",
                "columnType",
                "column_type",
                "column_name",
                "position",
            ):
                normalized.pop(transient_key, None)

            return normalized

    def _normalize_delete_column_payload(self, raw_op: dict[str, Any]) -> dict[str, Any]:
            normalized = dict(raw_op)
            for transient_key in ("columnId", "column_id", "columnIndex", "column_index"):
                normalized.pop(transient_key, None)
            return normalized

    def _normalize_merge_payload(
            self,
            raw_op: dict[str, Any],
            table_context: dict[str, Any] | None,
        ) -> dict[str, Any]:
            normalized = dict(raw_op)
            row_ids = normalized.get("row_ids")
            if row_ids is None:
                row_ids = normalized.get("rowIds")
            if row_ids is not None:
                normalized["row_ids"] = row_ids

            column_keys = normalized.get("column_keys")
            if column_keys is None:
                column_keys = normalized.get("columnKeys")
            column_ids = normalized.get("column_ids")
            if column_ids is None:
                column_ids = normalized.get("columnIds")
            if column_keys is None and isinstance(column_ids, list) and table_context is not None:
                column_by_id = table_context.get("column_by_id", {})
                resolved_keys = [
                    column_by_id.get(column_id, {}).get("key")
                    for column_id in column_ids
                ]
                if all(resolved_keys):
                    column_keys = resolved_keys
            if column_keys is not None:
                normalized["column_keys"] = column_keys

            merge_id = normalized.get("merge_id")
            if merge_id is None:
                merge_id = normalized.get("mergeId")
            if merge_id is not None:
                normalized["merge_id"] = merge_id

            for transient_key in ("rowIds", "columnKeys", "columnIds", "column_ids", "mergeId"):
                normalized.pop(transient_key, None)
            return normalized

    def _normalize_add_row_payload(
            self,
            raw_op: dict[str, Any],
            table_context: dict[str, Any] | None,
        ) -> dict[str, Any]:
            normalized = dict(raw_op)
            after_target = self._normalize_target_like(normalized.get("after"))
            before_target = self._normalize_target_like(normalized.get("before"))
            raw_position = normalized.get("position")
            if isinstance(raw_position, dict):
                if after_target is None:
                    after_target = self._normalize_target_like(raw_position.get("after"))
                if before_target is None:
                    before_target = self._normalize_target_like(raw_position.get("before"))

            if table_context is not None and after_target is None and before_target is None:
                row_ids = [
                    str(row.get("id"))
                    for row in table_context.get("rows", [])
                    if isinstance(row, dict) and row.get("id")
                ]
                position = str(raw_position or "").strip().lower()
                raw_index = normalized.get("rowIndex")
                if raw_index is None:
                    raw_index = normalized.get("row_index")
                if position in {"start", "first", "beginning"} and row_ids:
                    before_target = {"by": "id", "value": row_ids[0]}
                elif position in {"end", "last"}:
                    pass
                elif raw_index is not None and row_ids:
                    try:
                        index = int(raw_index)
                    except (TypeError, ValueError):
                        index = len(row_ids)
                    if index <= 0:
                        before_target = {"by": "id", "value": row_ids[0]}
                    elif index >= len(row_ids):
                        after_target = {"by": "id", "value": row_ids[-1]}
                    else:
                        before_target = {"by": "id", "value": row_ids[index]}

            if after_target is not None:
                normalized["after"] = after_target
            if before_target is not None:
                normalized["before"] = before_target
            for transient_key in ("position", "rowIndex", "row_index", "count"):
                normalized.pop(transient_key, None)
            return normalized

    def _normalize_resize_payload(
            self,
            raw_op: dict[str, Any],
            *,
            dimension: str,
        ) -> dict[str, Any]:
            normalized = dict(raw_op)
            if dimension == "row":
                value = normalized.get("height_px")
                if value is None and "heightPx" in normalized:
                    value = normalized.get("heightPx")
                normalized["height_px"] = value
                target = self._normalize_target_like(normalized.get("target"))
                if target is None:
                    target = self._normalize_target_like(normalized)
                for transient_key in ("heightPx", "rowId", "row_id", "rowIndex", "row_index"):
                    normalized.pop(transient_key, None)
            else:
                value = normalized.get("width_px")
                if value is None and "widthPx" in normalized:
                    value = normalized.get("widthPx")
                normalized["width_px"] = value
                target = self._normalize_column_target_like(normalized.get("target"))
                if target is None:
                    target = self._normalize_column_target_like(normalized)
                for transient_key in ("widthPx", "columnId", "column_id", "columnIndex", "column_index"):
                    normalized.pop(transient_key, None)
            if target is not None:
                normalized["target"] = target
            return normalized

    def _normalize_ops(
            self,
            *,
            skill_name: str,
            table_id: str,
            ops: list[dict[str, Any]],
        ) -> tuple[list[dict[str, Any]] | None, dict[str, Any] | None]:
            normalized_ops: list[dict[str, Any]] = []
            table_context = self._load_table_context(table_id)

            for index, op in enumerate(ops):
                if not isinstance(op, dict):
                    return None, self._pack_error(
                        skill_name,
                        message=f"Tool op #{index} must be one object.",
                        error_type="invalid_agent_op",
                        detail={"opIndex": index},
                    )

                raw_op = str(op.get("op") or "").strip().lower()
                normalized_name = AGENT_OP_ALIASES.get(raw_op, raw_op)
                if normalized_name not in SUPPORTED_AGENT_OPS:
                    return None, self._pack_error(
                        skill_name,
                        message=f"Unsupported table op '{raw_op}' at index {index}.",
                        error_type="unsupported_agent_op",
                        detail={
                            "opIndex": index,
                            "receivedOp": raw_op,
                            "normalizedOp": normalized_name,
                            "supportedOps": sorted(SUPPORTED_AGENT_OPS),
                        },
                    )

                normalized_op = {**op, "op": normalized_name}

                if normalized_name == "add_row":
                    cells = normalized_op.get("cells")
                    if cells is None and isinstance(normalized_op.get("row"), dict):
                        cells = normalized_op["row"].get("cells")
                    normalized_cells = self._normalize_row_cells_payload(cells, table_context)
                    if normalized_cells is not None:
                        normalized_op["cells"] = normalized_cells
                    normalized_op.pop("row", None)
                    normalized_op = self._normalize_add_row_payload(normalized_op, table_context)

                if normalized_name == "update_cell":
                    update_payload = self._normalize_update_payload(normalized_op, table_context)
                    if update_payload is not None:
                        normalized_op = update_payload

                if normalized_name == "batch_update":
                    updates = normalized_op.get("updates")
                    if isinstance(updates, list):
                        normalized_updates = []
                        for raw_update in updates:
                            normalized_update = self._normalize_update_payload(raw_update, table_context)
                            normalized_updates.append(normalized_update if normalized_update is not None else raw_update)
                        normalized_op["updates"] = normalized_updates

                if normalized_name in {"move_row", "delete_row"}:
                    target = self._normalize_target_like(normalized_op.get("target"))
                    if target is None:
                        target = self._normalize_target_like(normalized_op)
                    if target is not None:
                        normalized_op["target"] = target
                    if normalized_name == "delete_row":
                        for transient_key in ("rowId", "row_id", "rowIndex", "row_index"):
                            normalized_op.pop(transient_key, None)

                if normalized_name in {"move_column", "delete_column"}:
                    target = self._normalize_column_target_like(normalized_op.get("target"))
                    if target is None:
                        target = self._normalize_column_target_like(normalized_op)
                    if target is not None:
                        normalized_op["target"] = target

                if normalized_name == "move_row":
                    normalized_op = self._normalize_move_row_payload(normalized_op, table_context)

                if normalized_name == "add_column":
                    normalized_op = self._normalize_add_column_payload(normalized_op, table_context)

                if normalized_name == "move_column":
                    normalized_op = self._normalize_move_column_payload(normalized_op, table_context)

                if normalized_name == "delete_column":
                    normalized_op = self._normalize_delete_column_payload(normalized_op)

                if normalized_name == "resize_row":
                    normalized_op = self._normalize_resize_payload(normalized_op, dimension="row")

                if normalized_name == "resize_column":
                    normalized_op = self._normalize_resize_payload(normalized_op, dimension="column")

                if normalized_name in {"merge_cells", "unmerge_cells"}:
                    normalized_op = self._normalize_merge_payload(normalized_op, table_context)

                normalized_ops.append(normalized_op)

            return normalized_ops, None
