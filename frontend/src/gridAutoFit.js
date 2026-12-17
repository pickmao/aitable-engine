import { buildGridResizeOperation, clampGridResizeValue } from "./gridResize.js";
export function measureFitText(text, style, width, measure, kind) {
  const paddingX = parseFloat(style.paddingLeft) + parseFloat(style.paddingRight) + 2;
  const paddingY = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom) + 2;
  const lines = String(text ?? "").split(/\r?\n/);
  if (kind === "column") return Math.max(...lines.map(measure), 0) + paddingX + 12;
  const wrap = ["pre-wrap", "normal", "break-spaces"].includes(style.whiteSpace);
  const available = Math.max(1, width - paddingX);
  // Wrap by measured glyphs, retaining explicit line breaks, including CJK.
  let count = 0;
  for (const line of lines) {
    let current = ""; count++;
    if (!wrap) continue;
    for (const glyph of line) {
      if (current && measure(current + glyph) > available) { count++; current = glyph; }
      else current += glyph;
    }
  }
  return count * (parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.2) + paddingY;
}
export function autoFitOperations({ kind, ids, rows, columns, viewport }) {
  const canvas = document.createElement("canvas"), context = canvas.getContext("2d");
  if (!context) throw new Error("Text measurement is unavailable.");
  const ops = [], skipped = [];
  for (const id of new Set(ids)) {
    const item = (kind === "row" ? rows : columns).find((value) => value.id === id);
    if (!item) throw new Error("The target changed. Select it again.");
    let size = kind === "row" ? 32 : 80;
    const targets = kind === "row" ? columns.map((column) => ({ row: item, column })) : rows.map((row) => ({ row, column: item }));
    const header = kind === "column" ? viewport.querySelector(`[data-grid-column-header="${CSS.escape(id)}"] .column-title`) : null;
    if (header) {
      const style = getComputedStyle(header); context.font = style.font || `${style.fontSize} ${style.fontFamily}`;
      size = Math.max(size, context.measureText(header.textContent).width + 70);
    }
    for (const { row, column } of targets) {
      const cell = viewport.querySelector(`td[data-row-id="${CSS.escape(row.id)}"][data-column-key="${CSS.escape(column.key)}"]`);
      if (!cell || cell.rowSpan > 1 || cell.colSpan > 1) { skipped.push([row.id, column.key]); continue; }
      const content = cell.querySelector(".grid-cell-content") || cell.firstElementChild || cell;
      const contentStyle = getComputedStyle(content), style = getComputedStyle(cell);
      context.font = contentStyle.font || `${contentStyle.fontStyle} ${contentStyle.fontWeight} ${contentStyle.fontSize} ${contentStyle.fontFamily}`;
      size = Math.max(size, measureFitText(content.innerText, { ...Object.fromEntries(["paddingLeft", "paddingRight", "paddingTop", "paddingBottom", "whiteSpace"].map((name) => [name, style[name]])), fontSize: contentStyle.fontSize, lineHeight: contentStyle.lineHeight }, cell.getBoundingClientRect().width, (text) => context.measureText(text).width, kind));
    }
    ops.push(buildGridResizeOperation(kind, id, clampGridResizeValue(kind, size)));
  }
  return { ops, skipped };
}
