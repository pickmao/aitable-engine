from copy import deepcopy

from app.table_engine import TableDocument
from app.table_engine_v2 import TableEngineV2, Transaction


TABLE = {"meta": {"name": "Orders", "version": "tablespec.v2"},
    "columns": [{"id": "c1", "key": "name", "title": "Name", "type": "text"}],
    "columnOrder": ["c1"], "rows": [{"id": "r1", "cells": {"name": "Before"}}], "version": 1}


def apply(ops):
    result = TableEngineV2().apply_transaction(TableDocument.from_dict(deepcopy(TABLE)),
        Transaction.from_dict({"id": "workbench", "base_version": 1, "ops": ops}))
    assert result.ok, result.error
    return result


def test_mixed_cell_format_and_resize_snapshots_cover_initial_and_final_document():
    result = apply([
        {"op": "update_cell", "target": {"by": "id", "value": "r1"}, "column_key": "name", "value": "After"},
        {"op": "format_cells", "cells": [{"row_id": "r1", "column_key": "name"}], "format": {"fontWeight": "bold"}},
        {"op": "resize_row", "target": {"by": "id", "value": "r1"}, "height_px": 40},
    ])
    assert result.applied_tx.before.rows["r1"].value == TABLE["rows"][0]
    assert result.applied_tx.after.rows["r1"].value == result.document.rows[0].to_dict()
    engine = TableEngineV2()
    reverse = engine.generate_reverse_transaction(result.applied_tx, 2, tx_id="undo")
    undone = engine.apply_transaction(result.document, reverse)
    assert undone.ok, undone.error
    assert undone.applied_tx.after.rows["r1"].value == undone.document.rows[0].to_dict()
    assert undone.document.rows[0].to_dict() == TABLE["rows"][0]
    redo = engine.generate_reverse_transaction(undone.applied_tx, 3, tx_id="redo")
    redone = engine.apply_transaction(undone.document, redo)
    assert redone.ok, redone.error
    assert redone.document.rows[0].to_dict() == result.document.rows[0].to_dict()


def test_cell_then_delete_row_snapshot_reflects_absent_final_cell():
    result = apply([
        {"op": "update_cell", "target": {"by": "id", "value": "r1"}, "column_key": "name", "value": "After"},
        {"op": "delete_row", "target": {"by": "id", "value": "r1"}},
    ])
    assert not result.applied_tx.after.cells["r1:name"].exists
    reverse = TableEngineV2().generate_reverse_transaction(result.applied_tx, 2, tx_id="undo")
    undone = TableEngineV2().apply_transaction(result.document, reverse)
    assert undone.ok, undone.error
    assert undone.document.rows[0].to_dict() == TABLE["rows"][0]
