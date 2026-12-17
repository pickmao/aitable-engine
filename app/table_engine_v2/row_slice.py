"""Narrow execution path for a single explicitly identified cell."""
from app.table_engine import TableDocument
from app.table_engine_v2.tx import EngineResult, Transaction


def apply_row_edit(engine, table: dict, tx: Transaction) -> EngineResult:
    rows = table.get("rows") or []
    op = tx.ops[0] if len(tx.ops) == 1 else None
    if (len(rows) != 1 or op is None or op.op_type != "update_cell"
            or op.target is None or op.target.by != "id"
            or op.target.value != rows[0].get("id")):
        return EngineResult(ok=False, error={"type": "conflict", "statusCode": 409,
                                           "message": "The selected row no longer matches this position."})
    column = next((c for c in table["columns"] if c["key"] == op.params.get("column_key")), None)
    if not column or column.get("type") not in {"text", "number", "boolean"}:
        return EngineResult(ok=False, error={"type": "validation", "statusCode": 422,
                                           "message": "Unsupported column for window editing."})
    return engine.apply_transaction(TableDocument.from_dict(table), tx)
