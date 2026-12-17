export function parseGridAddress(text) {
  const match = /^\s*([a-z]+)([1-9]\d*)(?:\s*:\s*([a-z]+)([1-9]\d*))?\s*$/i.exec(String(text));
  if (!match) throw new Error("invalid_address");
  const column = (letters) => [...letters.toUpperCase()].reduce((index, letter) => index * 26 + letter.charCodeAt(0) - 64, 0) - 1;
  const a = { row: Number(match[2]) - 1, col: column(match[1]) };
  const b = match[3] ? { row: Number(match[4]) - 1, col: column(match[3]) } : a;
  if (![a.row, a.col, b.row, b.col].every(Number.isSafeInteger)) throw new Error("invalid_address");
  return { rowStart: Math.min(a.row, b.row), rowEnd: Math.max(a.row, b.row), colStart: Math.min(a.col, b.col), colEnd: Math.max(a.col, b.col) };
}

const filled = (value) => value !== null && value !== undefined && value !== "";

export function navigateGrid({ rows, columns, rowIndex, columnIndex, key, modifier = false, pageHeight = 400, rowHeights = [] }) {
  if (!rows.length || !columns.length || !rows[rowIndex] || !columns[columnIndex]) return null;
  let ri = rowIndex, ci = columnIndex;
  if (key === "Home") {
    ci = 0;
    if (modifier) ri = 0;
  } else if (key === "End") {
    ci = columns.length - 1;
    if (modifier) {
      ri = 0; ci = 0;
      rows.forEach((row, r) => columns.forEach((column, c) => {
        if (filled(row.cells?.[column.key])) { ri = Math.max(ri, r); ci = Math.max(ci, c); }
      }));
    }
  } else if (key === "PageDown" || key === "PageUp") {
    const step = key === "PageDown" ? 1 : -1;
    let distance = 0;
    while (ri + step >= 0 && ri + step < rows.length && distance < pageHeight) {
      distance += rowHeights[step > 0 ? ri : ri - 1] || 41;
      ri += step;
    }
  } else if (key.startsWith("Arrow")) {
    const vertical = key === "ArrowDown" || key === "ArrowUp";
    const step = key === "ArrowDown" || key === "ArrowRight" ? 1 : -1;
    const max = (vertical ? rows.length : columns.length) - 1;
    let index = vertical ? ri : ci;
    const value = (i) => vertical ? rows[i].cells?.[columns[ci].key] : rows[ri].cells?.[columns[i].key];
    if (modifier && index + step >= 0 && index + step <= max) {
      const contiguous = filled(value(index)) && filled(value(index + step));
      if (contiguous) {
        while (index + step >= 0 && index + step <= max && filled(value(index + step))) index += step;
      } else {
        do { index += step; } while (index + step >= 0 && index + step <= max && !filled(value(index)));
      }
    } else index = Math.max(0, Math.min(max, index + step));
    if (vertical) ri = index; else ci = index;
  } else return null;
  return { rowIndex: ri, columnIndex: ci };
}
