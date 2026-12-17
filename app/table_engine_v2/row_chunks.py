"""Sparse, one-row overlays. Calls below share the store's locked write transaction."""
from __future__ import annotations

from app.table_engine import TableDocument
from app.table_engine_v2.row_slice import apply_row_edit
from app.table_engine_v2.tx import EngineResult, Transaction


def apply_locked_row(store, conn, table_id: str, tx: Transaction, row_index: int, table: dict | None):
    if table is None:
        return EngineResult(ok=False, error={"type": "not_found", "message": "Table not found."})
    if not 0 <= row_index < table["rowCount"]:
        return EngineResult(ok=False, error={"type": "conflict", "message": "Row index out of range."})

    document = TableDocument.from_dict(table)
    prior = store._get_transaction_history_with_conn(table_id, tx.id, conn)
    duplicate = store._find_idempotent_transaction_result(prior, document, tx)
    if duplicate is not None:
        return duplicate
    if tx.base_version != document.version:
        history = store._get_history_since_version_with_conn(table_id, tx.base_version, conn)
        return EngineResult(ok=False, error=store._build_version_conflict_error(history, document, tx))

    result = apply_row_edit(store.engine, table, tx)
    if result.ok and result.applied_tx and result.document:
        store._persist_success(conn, table_id, result.document.to_dict(), result.applied_tx, row_index=row_index)
    return result


def merge_rows(table, start, chunks):
    """The row index is stable until the next full write. Fail closed on corrupt overlays."""
    rows = table["rows"]
    for index, row in chunks:
        offset = index - start
        if not 0 <= offset < len(rows) or rows[offset]["id"] != row["id"]:
            raise ValueError("Row chunk does not match its base snapshot.")
        rows[offset] = row
    return table
