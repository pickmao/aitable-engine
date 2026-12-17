// Statistics use authoritative values, never the formatted DOM text.
export function summarizeSelection(cells) {
  const seen = new Set();
  let nonEmptyCount = 0, numericCount = 0, sum = 0, correction = 0;
  for (const cell of cells) {
    const key = JSON.stringify([cell.rowId, cell.columnKey]);
    if (seen.has(key)) continue;
    seen.add(key);
    const value = cell.value;
    if (value !== null && value !== undefined && value !== "") nonEmptyCount += 1;
    const type = cell.column?.type;
    const format = cell.row?.format?.cellFormats?.[cell.columnKey]?.numberFormat ?? cell.column?.format?.numberFormat;
    const dateFormat = typeof format === "string" && /[yd]/i.test(format.replace(/"[^"]*"/g, ""));
    if (typeof value !== "number" || !Number.isFinite(value) || dateFormat || ["date", "datetime", "boolean", "bool"].includes(type)) continue;
    // Compensated summation avoids accumulating ordinary decimal rounding errors.
    const adjusted = value - correction;
    const total = sum + adjusted;
    correction = (total - sum) - adjusted;
    sum = total;
    numericCount += 1;
  }
  return { cellCount: seen.size, nonEmptyCount, numericCount, sum, average: numericCount ? sum / numericCount : null };
}

export function formatSelectionNumber(value, lang) {
  return value == null ? "—" : new Intl.NumberFormat(lang === "zh" ? "zh-CN" : "en-US", { maximumFractionDigits: 6 }).format(value);
}
