import { parseValueByColumn } from "./tableInteraction.js";

export function parseClipboardText(text) {
  const source = String(text ?? "");
  const matrix = [];
  let row = [], value = "", quoted = false, closed = false;
  const cell = () => { row.push(value); value = ""; closed = false; };
  for (let i = 0; i < source.length; i += 1) {
    const char = source[i];
    if (quoted) {
      if (char === '"' && source[i + 1] === '"') { value += '"'; i += 1; }
      else if (char === '"') { quoted = false; closed = true; }
      else { value += char; }
    } else if (char === '"' && !value && !closed) { quoted = true; }
    else if (char === "\t") { cell(); }
    else if (char === "\r" || char === "\n") {
      cell(); matrix.push(row); row = [];
      if (char === "\r" && source[i + 1] === "\n") i += 1;
    } else {
      if (closed) throw new Error("剪贴板引号后的内容无效");
      value += char;
    }
  }
  if (quoted) throw new Error("剪贴板内容含未闭合的引号");
  // Excel appends one record separator; it does not represent another row.
  if (value || row.length || !matrix.length || !/[\r\n]$/.test(source)) {
    cell(); matrix.push(row);
  }
  assertMatrix(matrix);
  return matrix;
}

function assertMatrix(matrix) {
  if (!Array.isArray(matrix) || !matrix.length || !Array.isArray(matrix[0]) || !matrix[0].length ||
      matrix.some((row) => !Array.isArray(row) || row.length !== matrix[0].length)) {
    throw new Error("粘贴内容必须是完整的矩形区域");
  }
}

export function serializeClipboardMatrix(matrix) {
  assertMatrix(matrix);
  return matrix.map((row) => row.map((value) => {
    const text = String(value ?? "");
    return /[\t\r\n"]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  }).join("\t")).join("\r\n");
}

function assertRange(rows, columns, range) {
  if (!range || ![range.rowStart, range.rowEnd, range.colStart, range.colEnd].every(Number.isInteger) ||
      range.rowStart < 0 || range.colStart < 0 || range.rowEnd < range.rowStart ||
      range.colEnd < range.colStart || range.rowEnd >= rows.length || range.colEnd >= columns.length) {
    throw new Error("所选区域超出表格范围");
  }
}

function update(row, column, value) {
  const parsed = value === "" || value == null ? null : parseValueByColumn(column, value);
  return { target: { by: "id", value: row.id }, column_key: column.key, value: parsed };
}

export function buildPasteUpdates({ matrix, rows, columns, range }) {
  assertMatrix(matrix);
  assertRange(rows, columns, range);
  const height = range.rowEnd - range.rowStart + 1;
  const width = range.colEnd - range.colStart + 1;
  const anchor = height === 1 && width === 1;
  const pasteHeight = anchor ? matrix.length : height;
  const pasteWidth = anchor ? matrix[0].length : width;
  if (pasteHeight % matrix.length || pasteWidth % matrix[0].length) {
    throw new Error("粘贴区域与所选区域大小不匹配");
  }
  assertRange(rows, columns, { ...range, rowEnd: range.rowStart + pasteHeight - 1, colEnd: range.colStart + pasteWidth - 1 });
  const updates = [];
  for (let r = 0; r < pasteHeight; r += 1) {
    for (let c = 0; c < pasteWidth; c += 1) {
      updates.push(update(rows[range.rowStart + r], columns[range.colStart + c], matrix[r % matrix.length][c % matrix[0].length]));
    }
  }
  return updates;
}

export function buildClearUpdates({ rows, columns, range }) {
  assertRange(rows, columns, range);
  const updates = [];
  for (let r = range.rowStart; r <= range.rowEnd; r += 1) {
    for (let c = range.colStart; c <= range.colEnd; c += 1) updates.push(update(rows[r], columns[c], null));
  }
  return updates;
}

export function buildFillUpdates({ rows, columns, range, direction }) {
  assertRange(rows, columns, range);
  if (direction !== "down" && direction !== "right") throw new Error("不支持的填充方向");
  const updates = [];
  for (let r = range.rowStart; r <= range.rowEnd; r += 1) {
    for (let c = range.colStart; c <= range.colEnd; c += 1) {
      if ((direction === "down" && r === range.rowStart) || (direction === "right" && c === range.colStart)) continue;
      const sourceRow = direction === "down" ? rows[range.rowStart] : rows[r];
      const sourceColumn = direction === "right" ? columns[range.colStart] : columns[c];
      updates.push(update(rows[r], columns[c], sourceRow.cells?.[sourceColumn.key]));
    }
  }
  return updates;
}

const empty = (value) => value == null || value === "";
const numeric = (value) => !empty(value) && (typeof value === "number" || (typeof value === "string" && value.trim() !== "")) && Number.isFinite(Number(value));
const isoDate = (value) => typeof value === "string" && /^\d{4}-\d{2}-\d{2}(?:T.*)?$/.test(value) && Number.isFinite(Date.parse(value));
function compare(left, right) {
  if (empty(left) || empty(right)) return Number(!empty(left)) - Number(!empty(right));
  if (numeric(left) && numeric(right)) return Number(left) - Number(right);
  if (isoDate(left) && isoDate(right)) return Date.parse(left) - Date.parse(right);
  return String(left).localeCompare(String(right), undefined, { numeric: true, sensitivity: "base" });
}

function matchesFilter(row, filter) {
  const actual = row.cells?.[filter.columnKey];
  const text = String(actual ?? "").toLocaleLowerCase();
  const wanted = String(filter.value ?? "").toLocaleLowerCase();
  switch (filter.operator) {
    case "empty": return empty(actual);
    case "notEmpty": return !empty(actual);
    case "contains": return text.includes(wanted);
    case "notContains": return !text.includes(wanted);
    case "equals": return compare(actual, filter.value) === 0;
    case "notEquals": return compare(actual, filter.value) !== 0;
    case "gt": return !empty(actual) && compare(actual, filter.value) > 0;
    case "gte": return !empty(actual) && compare(actual, filter.value) >= 0;
    case "lt": return !empty(actual) && compare(actual, filter.value) < 0;
    case "lte": return !empty(actual) && compare(actual, filter.value) <= 0;
    default: throw new Error("不支持的筛选条件");
  }
}

export function applyGridView(rows, { filters = [], filterJoin = "and", sorts = [] } = {}) {
  const active = filters.filter((filter) => filter.columnKey);
  return rows.map((row, index) => ({ row, index }))
    .filter(({ row }) => !active.length || (filterJoin === "or" ? active.some((f) => matchesFilter(row, f)) : active.every((f) => matchesFilter(row, f))))
    .sort((a, b) => {
      for (const sort of sorts) {
        const result = compare(a.row.cells?.[sort.columnKey], b.row.cells?.[sort.columnKey]);
        if (result) return result * (sort.direction === "desc" ? -1 : 1);
      }
      return a.index - b.index;
    }).map(({ row }) => row);
}

function searchPattern(query, caseSensitive, wholeCell) {
  const escaped = String(query).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(wholeCell ? `^${escaped}$(?![\\s\\S])` : escaped, caseSensitive ? "g" : "gi");
}

export function findGridMatches({ rows, columns, query, caseSensitive = false, wholeCell = false }) {
  if (query == null || String(query) === "") return [];
  const pattern = searchPattern(query, caseSensitive, wholeCell);
  const matches = [];
  rows.forEach((row, rowIndex) => columns.forEach((column, columnIndex) => {
    const value = row.cells?.[column.key];
    pattern.lastIndex = 0;
    if (pattern.test(String(value ?? ""))) matches.push({ rowId: row.id, columnKey: column.key, rowIndex, columnIndex, value });
  }));
  return matches;
}

export function replaceGridText(value, query, replacement, { caseSensitive = false, wholeCell = false } = {}) {
  if (query == null || String(query) === "") return value;
  return String(value ?? "").replace(searchPattern(query, caseSensitive, wholeCell), () => String(replacement ?? ""));
}
