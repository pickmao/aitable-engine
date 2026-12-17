const modulo = (n, length) => ((n % length) + length) % length;
const dateValue = (value) => {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const time = Date.parse(`${value}T00:00:00Z`);
  return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === value ? time : null;
};
export function fillDestination(source, row, column) {
  const vertical = row < source.rowStart || row > source.rowEnd;
  const horizontal = column < source.colStart || column > source.colEnd;
  if (vertical === horizontal) return null; // Inside the source or a diagonal drag.
  return vertical ? { rowStart: Math.min(row, source.rowStart), rowEnd: Math.max(row, source.rowEnd), colStart: source.colStart, colEnd: source.colEnd, axis: "row" }
    : { rowStart: source.rowStart, rowEnd: source.rowEnd, colStart: Math.min(column, source.colStart), colEnd: Math.max(column, source.colEnd), axis: "column" };
}
function progression(values, allowDates = false) {
  if (values.length < 2) return null;
  const numbers = values.every((value) => typeof value === "number" && Number.isFinite(value));
  if (!numbers && !allowDates) return null;
  const parsed = numbers ? values : values.map(dateValue);
  if (parsed.some((value) => value == null)) return null;
  const step = parsed[1] - parsed[0];
  if (!parsed.every((value, i) => Math.abs(value - (parsed[0] + step * i)) <= Math.max(1, Math.abs(value)) * 1e-12)) return null;
  return (index) => {
    const result = parsed[0] + step * index;
    if (!Number.isFinite(result)) throw new Error("Series exceeds the supported numeric range.");
    if (numbers) return result;
    const date = new Date(result);
    if (!Number.isFinite(date.getTime()) || date.getUTCFullYear() < 1 || date.getUTCFullYear() > 9999) throw new Error("Series exceeds the supported date range.");
    return date.toISOString().slice(0, 10);
  };
}
export function buildDragFillUpdates({ rows, columns, source, destination, mode = "copy" }) {
  if (!destination || !["copy", "series"].includes(mode)) throw new Error("Choose a valid fill direction and mode.");
  if (!rows[destination.rowEnd] || !columns[destination.colEnd] || destination.rowStart < 0 || destination.colStart < 0) throw new Error("Fill target is outside the loaded view.");
  const updates = [];
  const vertical = destination.axis === "row";
  const lanes = new Map();
  for (let r = destination.rowStart; r <= destination.rowEnd; r++) {
    for (let c = destination.colStart; c <= destination.colEnd; c++) {
      if (r >= source.rowStart && r <= source.rowEnd && c >= source.colStart && c <= source.colEnd) continue;
      const laneKey = vertical ? c : r;
      if (!lanes.has(laneKey)) {
        const seed = vertical ? rows.slice(source.rowStart, source.rowEnd + 1).map((row) => row.cells?.[columns[c].key] ?? "")
          : columns.slice(source.colStart, source.colEnd + 1).map((column) => rows[r].cells?.[column.key] ?? "");
        const allowDates = vertical ? columns[c].type === "date"
          : columns.slice(destination.colStart, destination.colEnd + 1).every((column) => column.type === "date");
        lanes.set(laneKey, { seed, series: mode === "series" ? progression(seed, allowDates) : null });
      }
      const { seed, series } = lanes.get(laneKey);
      const index = vertical ? r - source.rowStart : c - source.colStart;
      const value = series ? series(index) : seed[modulo(index, seed.length)];
      updates.push({ target: { by: "id", value: rows[r].id }, column_key: columns[c].key, value });
      if (updates.length > 10000) throw new Error("Fill at most 10,000 cells at a time.");
    }
  }
  return updates;
}
