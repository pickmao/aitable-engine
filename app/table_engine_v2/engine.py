"""Transaction coordinator for the v2 table engine."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.table_engine.schema import TableDocument
from app.table_engine.validator import MAX_COLUMNS, MAX_ROWS, validate_document
from app.table_engine_v2.engine_access_sets import TableAccessSetMixin
from app.table_engine_v2.engine_helpers import (
    _cell_key,
    _column_snapshot,
    _dedupe_preserve_order,
    _gen_col_id,
    _gen_row_id,
    _resolve_column,
    _resolve_column_optional,
    _resolve_reverse_row_ref,
    _resolve_row,
    _resolve_row_optional,
    _row_snapshot,
)
from app.table_engine_v2.engine_operations import TableOperationExecutorMixin
from app.table_engine_v2.engine_reverse import TableReverseTransactionMixin
from app.table_engine_v2.errors import (
    OpExecutionError,
    ResolveTargetError,
    ValidationError,
    VersionConflictError,
)
from app.table_engine_v2.tx import AppliedTx, Diff, EngineResult, SnapshotValue, Transaction


class TableEngineV2(
    TableAccessSetMixin,
    TableReverseTransactionMixin,
    TableOperationExecutorMixin,
):
    """Coordinate validation and atomic transaction application."""

    def apply_transaction(
            self,
            document: TableDocument,
            tx: Transaction,
        ) -> EngineResult:
            if tx.base_version != document.version:
                return EngineResult(
                    ok=False,
                    error=VersionConflictError(
                        base_version=tx.base_version,
                        current_version=document.version,
                    ).to_dict(),
                )

            new_doc = deepcopy(document)
            normalized_tx = deepcopy(tx)
            before = Diff()
            after = Diff()
            write_refs: list[str] = []

            for index, op in enumerate(normalized_tx.ops):
                try:
                    write_refs.extend(self._apply_single_op(new_doc, op, index, before, after))
                except (ResolveTargetError, ValidationError, OpExecutionError) as exc:
                    return EngineResult(ok=False, error=exc.to_dict())
                except Exception as exc:
                    return EngineResult(
                        ok=False,
                        error=OpExecutionError(op.op_type, index, str(exc)).to_dict(),
                    )

            new_doc.version += 1
            # Existing large imports may be edited and replayed without lifting
            # the growth limits for ordinary tables or legacy imports.
            ok, err = validate_document(
                new_doc,
                max_columns=max(MAX_COLUMNS, min(300, len(document.columns))),
                max_rows=max(MAX_ROWS, min(100_000, len(document.rows))),
            )
            if not ok:
                return EngineResult(ok=False, error=ValidationError(err).to_dict())

            normalized_tx.read_set = _dedupe_preserve_order(
                normalized_tx.read_set or self.infer_read_set(document, normalized_tx)
            )
            normalized_tx.write_set = _dedupe_preserve_order(write_refs)

            # A transaction can edit a cell, format its row and then edit the
            # cell again. Per-operation snapshots may capture intermediate
            # values; history must describe the initial and final documents.
            for snapshots, snapshot_doc in ((before, document), (after, new_doc)):
                snapshot_rows = {row.id: row for row in snapshot_doc.rows}
                snapshot_columns = {column.id: column for column in snapshot_doc.columns}
                for cell_ref in snapshots.cells:
                    row_id, column_key = cell_ref.split(":", 1)
                    row = snapshot_rows.get(row_id)
                    exists = row is not None and column_key in row.cells
                    snapshots.cells[cell_ref] = SnapshotValue(
                        exists=exists, value=deepcopy(row.cells[column_key]) if exists else None,
                    )
                for row_id in snapshots.rows:
                    row = snapshot_rows.get(row_id)
                    snapshots.rows[row_id] = SnapshotValue(
                        exists=row is not None, value=_row_snapshot(row) if row is not None else None,
                    )
                for column_id in snapshots.columns:
                    column = snapshot_columns.get(column_id)
                    snapshots.columns[column_id] = SnapshotValue(
                        exists=column is not None, value=_column_snapshot(column) if column is not None else None,
                    )

            applied_tx = AppliedTx(
                id=normalized_tx.id,
                original_tx=normalized_tx,
                before=before,
                after=after,
                meta=normalized_tx.meta,
                request_fingerprint=tx.request_fingerprint(),
            )
            return EngineResult(ok=True, document=new_doc, applied_tx=applied_tx)

    def apply_history(
            self,
            initial: TableDocument,
            history: list[AppliedTx],
        ) -> TableDocument:
            current = deepcopy(initial)
            for applied_tx in history:
                result = self.apply_transaction(current, applied_tx.original_tx)
                if not result.ok or result.document is None:
                    message = result.error.get("message", "unknown error") if result.error else "unknown error"
                    raise ValueError(f"history replay failed at tx {applied_tx.id}: {message}")
                current = result.document
            return current


def apply_transaction(
    document: TableDocument | dict[str, Any],
    tx: Transaction | dict[str, Any],
) -> EngineResult:
    engine = TableEngineV2()
    if isinstance(document, dict):
        document = TableDocument.from_dict(document)
    if isinstance(tx, dict):
        tx = Transaction.from_dict(tx)
    return engine.apply_transaction(document, tx)
