export { getMergedCellRenderInfo } from "./excelMergeLookup.js";

export function formatExcelCommentTitle(comment) {
  if (!comment) {
    return undefined;
  }
  const author = comment.author ? `${comment.author}: ` : "";
  return `Excel comment: ${author}${comment.text || ""}`;
}

export function getCellCommentPreview(comment) {
  if (!comment?.text) {
    return null;
  }
  const text = String(comment.text).replace(/\s+/g, " ").trim();
  if (!text) {
    return null;
  }
  return {
    author: comment.author ? String(comment.author).trim() : "",
    text: text.length > 80 ? `${text.slice(0, 77)}...` : text,
  };
}

export function formatExcelImagesTitle(images) {
  if (!Array.isArray(images) || !images.length) {
    return undefined;
  }
  return images
    .slice(0, 5)
    .map((image) => {
      const size = image.widthPx && image.heightPx ? ` ${image.widthPx}x${image.heightPx}px` : "";
      const format = image.format ? ` ${String(image.format).toUpperCase()}` : "";
      return `Excel image ${image.ref || ""}${format}${size}`.trim();
    })
    .join("\n");
}

export function getCellImageThumbnail(images) {
  if (!Array.isArray(images)) {
    return null;
  }
  return images.find((image) => typeof image?.thumbnailDataUrl === "string" && image.thumbnailDataUrl) || null;
}

export function formatExcelChartsTitle(charts) {
  if (!Array.isArray(charts) || !charts.length) {
    return undefined;
  }
  return charts
    .slice(0, 5)
    .map((chart) => {
      const title = chart.title ? ` "${chart.title}"` : "";
      const series = Number.isFinite(Number(chart.seriesCount)) ? ` ${chart.seriesCount} series` : "";
      return `Excel chart ${chart.ref || ""} ${chart.chartType || "Chart"}${title}${series}`.trim();
    })
    .join("\n");
}

export function getCellChartPreview(charts) {
  if (!Array.isArray(charts)) {
    return null;
  }
  return charts[0] || null;
}

export function formatChartTypeLabel(chartType) {
  return String(chartType || "Chart")
    .replace(/Chart$/i, "")
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .trim() || "Chart";
}

export function formatExcelPivotTablesTitle(pivotTables) {
  if (!Array.isArray(pivotTables) || !pivotTables.length) {
    return undefined;
  }
  return pivotTables
    .slice(0, 5)
    .map((pivotTable) => {
      const fields = Number.isFinite(Number(pivotTable.fieldCount)) ? ` ${pivotTable.fieldCount} fields` : "";
      return `Excel pivot table ${pivotTable.ref || ""} ${pivotTable.name || ""}${fields}`.trim();
    })
    .join("\n");
}

export function getCellPivotTablePreview(pivotTables) {
  if (!Array.isArray(pivotTables)) {
    return null;
  }
  return pivotTables[0] || null;
}

export function joinCellTitles(...titles) {
  return titles.filter(Boolean).join("\n\n") || undefined;
}
