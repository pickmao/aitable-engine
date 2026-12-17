export function getColumnLabel(index) {
  let value = index + 1;
  let label = "";

  while (value > 0) {
    const remainder = (value - 1) % 26;
    label = String.fromCharCode(65 + remainder) + label;
    value = Math.floor((value - 1) / 26);
  }

  return label;
}

export function parseValueByColumn(column, value) {
  if (!column) {
    return value;
  }

  if (column.type === "number") {
    const num = Number(value);
    return Number.isNaN(num) ? value : num;
  }
  return value;
}

export function humanWriteSet(writeSet) {
  if (!Array.isArray(writeSet) || !writeSet.length) {
    return "none";
  }
  return writeSet.join(", ");
}

export function dedupeRefs(refs) {
  const seen = new Set();
  const result = [];

  for (const ref of refs) {
    const key = `${ref.rowId}:${ref.columnKey}`;
    if (seen.has(key)) {
      continue;
    }
    seen.add(key);
    result.push(ref);
  }

  return result;
}

export function getRangeFromCells(anchor, focus, rowIndexById, columnIndexByKey) {
  if (!anchor || !focus) {
    return null;
  }

  const rowStart = rowIndexById.get(anchor.rowId);
  const rowEnd = rowIndexById.get(focus.rowId);
  const colStart = columnIndexByKey.get(anchor.columnKey);
  const colEnd = columnIndexByKey.get(focus.columnKey);

  if (
    rowStart === undefined ||
    rowEnd === undefined ||
    colStart === undefined ||
    colEnd === undefined
  ) {
    return null;
  }

  return {
    rowStart: Math.min(rowStart, rowEnd),
    rowEnd: Math.max(rowStart, rowEnd),
    colStart: Math.min(colStart, colEnd),
    colEnd: Math.max(colStart, colEnd),
  };
}
