import { getExcelColumnIndex, getExcelRowIndex, getMergedCells } from "./excelTableModel.js";

// React table snapshots and filtered/sorted arrays are immutable. Weak keys
// release old views and rebuild the index after edits, filtering or sorting.
const viewIndexes = new WeakMap();
const coveredFocus = new WeakMap();

function buildIndex(table, rows, columns) {
  const cells = new Map();
  for (const merge of getMergedCells(table)) {
    const native = Array.isArray(merge?.rowIds) && Array.isArray(merge?.columnIds);
    const rowIds = native ? new Set(merge.rowIds) : null;
    const columnIds = native ? new Set(merge.columnIds) : null;
    const mergedRows = rows.filter((row, index) => {
      if (native) return rowIds.has(row?.id);
      const position = getExcelRowIndex(table, row, index);
      return position >= Number(merge.startRow) && position <= Number(merge.endRow);
    });
    const mergedColumns = columns.filter((column, index) => {
      if (native) return columnIds.has(column?.id);
      const position = getExcelColumnIndex(table, column, index);
      return position >= Number(merge.startCol) && position <= Number(merge.endCol);
    });
    const coveredCell = Object.freeze({ covered: true });
    coveredFocus.set(coveredCell, { anchorRowId: mergedRows[0]?.id, anchorColumnKey: mergedColumns[0]?.key });
    const anchor = mergedRows.length === 1 && mergedColumns.length === 1
      ? null
      : { rowSpan: mergedRows.length, colSpan: mergedColumns.length };
    for (const [rowIndex, row] of mergedRows.entries()) {
      if (!cells.has(row.id)) cells.set(row.id, new Map());
      const rowCells = cells.get(row.id);
      for (const [columnIndex, column] of mergedColumns.entries()) {
        // Preserve first-range precedence, including one-cell ranges.
        if (!rowCells.has(column.id)) {
          rowCells.set(column.id, rowIndex === 0 && columnIndex === 0 ? anchor : coveredCell);
        }
      }
    }
  }
  return cells;
}

export function getMergedCellRenderInfo({ table, rows, columns, row, column }) {
  if (!table) return null;
  let rowViews = viewIndexes.get(table);
  if (!rowViews) viewIndexes.set(table, rowViews = new WeakMap());
  let columnViews = rowViews.get(rows);
  if (!columnViews) rowViews.set(rows, columnViews = new WeakMap());
  let index = columnViews.get(columns);
  if (!index) columnViews.set(columns, index = buildIndex(table, rows, columns));
  return index.get(row?.id)?.get(column?.id) ?? null;
}

export function getMergedCellFocus(params) { return coveredFocus.get(getMergedCellRenderInfo(params)) || null; }
