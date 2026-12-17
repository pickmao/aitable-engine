"""Built-in Excel adapter, loaded only for template workbooks."""
from __future__ import annotations

import json
from pathlib import PurePath

from app.capabilities.results import TableCommandResultV2
from app.services.table_access_v2 import build_table_acl
from app.services.workbook_template import inspect_changes, render_template

__all__ = ["publish_template", "formula_fields", "inspect_changes", "render_template"]


def publish_template(store, plan, content, actor_user_id, workspace_id):
    from app.expr import evaluate_table
    from app.services.excel_import_service_v2 import import_excel_workbook_v2
    from app.services.workbook_template import capture_mapping

    options = plan["options"]
    filename = plan["source"]["filename"]
    name = options.get("tableName") or PurePath(filename).stem
    anchor_id = store.gen_table_id()
    workbook_id = "wb_" + plan["importId"] + "." + anchor_id

    def publish(parsed):
        if [info["sheetName"] for _, info in parsed] != options["sheetNames"]:
            raise ValueError("工作表选择发生变化")
        ids = [anchor_id] + [store.gen_table_id() for _ in parsed[1:]]
        records, results = [], []
        for index, (table, info) in enumerate(parsed):
            mapping = capture_mapping(content, info["sheetName"], table, info)
            meta = dict(id=workbook_id, sheetName=info["sheetName"], index=index,
                        tableIds=ids, name=name, version=1)
            source = dict(workspaceId=workspace_id, acl=build_table_acl(actor_user_id, None),
                          workbook=meta, templateMapping=mapping)
            records.append(dict(table_id=ids[index], owner_key=actor_user_id, table=table, source=source))
            results.append(TableCommandResultV2(
                ok=True, type="table", table_id=ids[index], table=evaluate_table(table),
                workspace_id=workspace_id, current_version=table.get("version", 1), content="已导入",
            ))
        store.create_batch(records)
        return results

    result = import_excel_workbook_v2(
        content=content, filename=filename, actor_user_id=actor_user_id, workspace_id=workspace_id,
        table_name=options.get("tableName"), sheet_names=options["sheetNames"],
        sheet_options=json.dumps(options["sheetOptions"]), batch_publisher=publish,
    )
    if result.ok:
        result.extra["workbookId"] = workbook_id
    return result


def formula_fields(table, info):
    """Translate worksheet coordinates into stable engine identifiers for readers."""
    from openpyxl.utils import coordinate_to_tuple

    area = info["dataRange"]
    fields = {}
    for coordinate in info["formulaCells"]:
        row, column = coordinate_to_tuple(coordinate)
        y, x = row - area["startRow"], column - area["startCol"]
        if 0 <= y < len(table["rows"]) and 0 <= x < len(table["columns"]):
            fields.setdefault(table["columns"][x]["key"], set()).add(table["rows"][y]["id"])
    return fields
