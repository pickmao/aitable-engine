from __future__ import annotations

import json
from pathlib import Path

from app.table_engine import TableDocument
from app.table_engine_v2 import TableEngineV2, Transaction


FIXTURE = Path(__file__).parent.parent / "fixtures" / "ops_cases" / "sample_table.json"


def load_document() -> TableDocument:
    with FIXTURE.open("r", encoding="utf-8") as file:
        document = TableDocument.from_dict(json.load(file))
    document.get_column_by_id("col_001").format = {"backgroundColor": "#ffffff"}
    document.get_row_by_id("row_001").format = {"hidden": False}
    return document


def test_resize_dimensions_are_versioned_and_reversible() -> None:
    engine = TableEngineV2()
    document = load_document()
    result = engine.apply_transaction(
        document,
        Transaction.from_dict(
            {
                "id": "tx_resize_grid",
                "base_version": 1,
                "ops": [
                    {
                        "op": "resize_column",
                        "target": {"by": "id", "value": "col_001"},
                        "width_px": 224,
                    },
                    {
                        "op": "resize_row",
                        "target": {"by": "id", "value": "row_001"},
                        "height_px": 76,
                    },
                ],
            }
        ),
    )

    assert result.ok is True
    assert result.document is not None
    assert result.applied_tx is not None
    assert result.document.version == 2
    assert result.document.get_column_by_id("col_001").format == {
        "backgroundColor": "#ffffff",
        "widthPx": 224,
    }
    assert result.document.get_row_by_id("row_001").format == {
        "hidden": False,
        "heightPx": 76,
    }
    assert result.applied_tx.original_tx.write_set == [
        "column:col_001",
        "row:row_001",
    ]
    assert result.applied_tx.before.columns["col_001"].value["format"] == {
        "backgroundColor": "#ffffff",
    }
    assert result.applied_tx.before.rows["row_001"].value["format"] == {
        "hidden": False,
    }

    reverse_tx = engine.generate_reverse_transaction(
        result.applied_tx,
        base_version=2,
        tx_id="tx_resize_grid:undo",
    )
    reversed_result = engine.apply_transaction(result.document, reverse_tx)

    assert reversed_result.ok is True
    assert reversed_result.document is not None
    assert reversed_result.document.get_column_by_id("col_001").format == {
        "backgroundColor": "#ffffff",
    }
    assert reversed_result.document.get_row_by_id("row_001").format == {
        "hidden": False,
    }


def test_resize_dimension_limits_are_validated_atomically() -> None:
    engine = TableEngineV2()
    document = load_document()
    result = engine.apply_transaction(
        document,
        Transaction.from_dict(
            {
                "id": "tx_resize_invalid",
                "base_version": 1,
                "ops": [
                    {
                        "op": "resize_column",
                        "target": {"by": "id", "value": "col_001"},
                        "width_px": 79,
                    },
                    {
                        "op": "resize_row",
                        "target": {"by": "id", "value": "row_001"},
                        "height_px": 400,
                    },
                ],
            }
        ),
    )

    assert result.ok is False
    assert result.error["type"] == "error"
    assert result.error["op_type"] == "resize_column"
    assert document.get_column_by_id("col_001").format == {
        "backgroundColor": "#ffffff",
    }
    assert document.get_row_by_id("row_001").format == {"hidden": False}
