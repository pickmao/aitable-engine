from __future__ import annotations

from datetime import date
from io import BytesIO
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook

from app.expr import evaluate_table
from app.services.excel_export_service_v2 import (
    ExcelExportError,
    build_excel_workbook_v2,
    export_table_xlsx_v2,
)
from app.services.product_audit_store_v2 import (
    InMemoryProductAuditStoreV2,
    reset_product_audit_store_v2,
)
from app.services.table_store_provider_v2 import reset_table_store_v2
from app.table_engine_v2 import InMemoryTableStoreV2


def _styled_formula_table() -> dict:
    return {
        "meta": {
            "version": "tablespec.v2",
            "name": "销售/明细:*?",
            "excel": {
                "freezePane": {"frozenRows": 2, "frozenColumns": 1},
                "mergedCells": ["A1:B1"],
                "hyperlinks": [{"ref": "A2", "target": "https://example.com"}],
            },
        },
        "columns": [
            {
                "id": "col_name",
                "key": "name",
                "title": "姓名",
                "type": "text",
                "format": {
                    "hidden": True,
                    "excelColumnWidth": 22,
                    "textColor": "#123456",
                    "backgroundColor": "#fff2cc",
                    "fontWeight": "bold",
                    "horizontalAlign": "left",
                    "wrapText": True,
                    "border": {
                        "bottom": {"style": "solid", "widthPx": 1, "color": "#999999"},
                    },
                },
            },
            {
                "id": "col_price",
                "key": "price",
                "title": "单价",
                "type": "number",
                "format": {"excelNumberFormat": "#,##0.00", "widthPx": 145},
            },
            {"id": "col_qty", "key": "qty", "title": "数量", "type": "number"},
            {
                "id": "col_total",
                "key": "total",
                "title": "总额",
                "type": "formula",
                "expr": "price * qty",
                "result_type": "number",
            },
            {"id": "col_date", "key": "date", "title": "日期", "type": "date"},
            {"id": "col_attack", "key": "attack", "title": "备注", "type": "text"},
        ],
        "columnOrder": [
            "col_price",
            "col_total",
            "col_name",
            "col_date",
            "col_attack",
            "col_price",
        ],
        "rows": [
            {
                "id": "row_1",
                "cells": {
                    "name": "张三",
                    "price": 12.5,
                    "qty": 2,
                    "total": None,
                    "date": "2026-08-15",
                    "attack": "=HYPERLINK(\"https://evil.example\",\"click\")",
                },
                "format": {"hidden": True, "excelRowHeight": 31.5},
            },
            {
                "id": "row_2",
                "cells": {
                    "name": {"display": "李四"},
                    "price": "3.5",
                    "qty": 4,
                    "total": None,
                    "date": "2026-08-16T08:30:00+08:00",
                    "attack": "+SUM(1,1)",
                },
            },
        ],
        "summaries": [],
        "version": 7,
    }


def test_build_excel_workbook_exports_values_order_styles_and_hidden_flags():
    evaluated = evaluate_table(_styled_formula_table())

    content, row_count, column_count = build_excel_workbook_v2(evaluated)

    assert row_count == 2
    assert column_count == 6
    with ZipFile(BytesIO(content)) as package:
        assert package.testzip() is None
        assert {
            "[Content_Types].xml",
            "xl/workbook.xml",
            "xl/worksheets/sheet1.xml",
            "xl/styles.xml",
        }.issubset(package.namelist())
    workbook = load_workbook(BytesIO(content), data_only=False)
    assert workbook.sheetnames == ["销售_明细___"]
    worksheet = workbook.active
    assert [worksheet.cell(1, index).value for index in range(1, 7)] == [
        "单价",
        "总额",
        "姓名",
        "日期",
        "备注",
        "数量",
    ]
    assert worksheet["A2"].value == 12.5
    assert worksheet["B2"].value == 25
    assert worksheet["B2"].data_type == "n"
    assert worksheet["E2"].value.startswith("=HYPERLINK")
    assert worksheet["E2"].data_type == "s"
    assert worksheet["E3"].value == "+SUM(1,1)"
    assert worksheet["E3"].data_type == "s"
    assert worksheet["D2"].value.date() == date(2026, 8, 15)
    assert worksheet["D3"].value.hour == 0
    assert worksheet["F2"].value == 2
    assert worksheet.column_dimensions["C"].hidden is True
    assert worksheet.column_dimensions["C"].width == 22
    assert worksheet.column_dimensions["A"].width == 20
    assert worksheet.row_dimensions[2].hidden is True
    assert worksheet.row_dimensions[2].height == 31.5
    assert worksheet["A2"].number_format == "#,##0.00"
    assert worksheet["C2"].font.bold is True
    assert worksheet["C2"].font.color.rgb == "FF123456"
    assert worksheet["C2"].fill.fgColor.rgb == "FFFFF2CC"
    assert worksheet["C2"].alignment.wrap_text is True
    assert worksheet["C2"].border.bottom.style == "thin"
    assert worksheet.freeze_panes == "B3"
    assert worksheet.auto_filter.ref == "A1:F3"
    assert not worksheet.merged_cells.ranges
    assert worksheet["A2"].hyperlink is None


def test_build_excel_workbook_rejects_empty_schema_and_large_table():
    with pytest.raises(ExcelExportError) as empty_error:
        build_excel_workbook_v2({"columns": [], "rows": []})
    assert empty_error.value.error_type == "empty_table_schema"
    assert empty_error.value.status_code == 422

    with pytest.raises(ExcelExportError) as large_error:
        build_excel_workbook_v2(
            {
                "columns": [{"id": "c1", "key": "value", "title": "Value", "type": "text"}],
                "columnOrder": ["c1"],
                "rows": [{"id": f"row_{index}", "cells": {"value": index}} for index in range(3)],
            },
            max_rows=2,
        )
    assert large_error.value.error_type == "export_too_large"
    assert large_error.value.details == {
        "rowCount": 3,
        "columnCount": 1,
        "maxRows": 2,
        "maxColumns": 100,
    }


def test_export_uses_the_snapshot_captured_before_a_concurrent_edit():
    class MutatingAfterReadStore(InMemoryTableStoreV2):
        def get_state(self, table_id: str):
            snapshot = super().get_state(table_id)
            current = self._store[table_id]["table"]
            current["rows"][0]["cells"]["name"] = "After snapshot"
            current["version"] = 2
            self._store[table_id]["version"] = 2
            return snapshot

    store = MutatingAfterReadStore()
    store.save_initial_table(
        "tbl_snapshot",
        {
            "meta": {"name": "Snapshot"},
            "columns": [{"id": "c1", "key": "name", "title": "Name", "type": "text"}],
            "columnOrder": ["c1"],
            "rows": [{"id": "r1", "cells": {"name": "Before snapshot"}}],
            "summaries": [],
            "version": 1,
        },
        owner_key="owner",
        source={"acl": {"owner": "owner", "editors": [], "viewers": []}},
    )
    reset_table_store_v2(store)
    reset_product_audit_store_v2(InMemoryProductAuditStoreV2())

    artifact = export_table_xlsx_v2("tbl_snapshot", actor_user_id="owner")

    workbook = load_workbook(BytesIO(artifact.content), data_only=False)
    assert artifact.source_version == 1
    assert workbook.active["A2"].value == "Before snapshot"
    assert store._store["tbl_snapshot"]["table"]["version"] == 2
    assert store._store["tbl_snapshot"]["table"]["rows"][0]["cells"]["name"] == "After snapshot"
