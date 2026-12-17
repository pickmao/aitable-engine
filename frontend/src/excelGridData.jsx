import {
  getAutoFilter,
  getCellCharts,
  getCellComment,
  getCellHyperlink,
  getCellImages,
  getCellPivotTables,
  getHyperlinkDisplayHint,
  getSafeHyperlinkHref,
} from "./excelTableModel.js";
import {
  formatExcelChartsTitle,
  formatExcelImagesTitle,
  formatExcelPivotTablesTitle,
  getCellChartPreview,
  getCellCommentPreview,
  getCellImageThumbnail,
  getCellPivotTablePreview,
  joinCellTitles,
} from "./excelCellPresentation.jsx";
import {
  GRID_AUTO_WRAP_MAX_LINES,
  GRID_MAX_AUTO_ROW_HEIGHT_PX,
  isExcelWrapText,
} from "./excelGridStyle.js";

export function getAutoFilterColumns(table, columns) {
  const autoFilter = getAutoFilter(table);
  if (!autoFilter || !Array.isArray(columns)) {
    return [];
  }
  const startCol = Math.max(1, Number(autoFilter.startCol) || 1);
  const endCol = Math.max(startCol, Number(autoFilter.endCol) || startCol);
  return columns.filter((column, index) => {
    const excelColIndex = index + 1;
    return excelColIndex >= startCol && excelColIndex <= endCol && !column?.format?.hidden;
  });
}

export function applyExcelColumnFilters(rows, filters) {
  const activeFilters = Object.entries(filters || {})
    .map(([key, value]) => [key, String(value || "").trim().toLowerCase()])
    .filter(([, value]) => value);
  if (!activeFilters.length) {
    return rows;
  }
  return rows.filter((row) =>
    activeFilters.every(([key, query]) => String(row.cells?.[key] ?? "").toLowerCase().includes(query)),
  );
}

export function compareExcelCellValues(left, right) {
  const leftNumber = Number(left);
  const rightNumber = Number(right);
  const leftIsNumber = left !== null && left !== "" && Number.isFinite(leftNumber);
  const rightIsNumber = right !== null && right !== "" && Number.isFinite(rightNumber);
  if (leftIsNumber && rightIsNumber) {
    return leftNumber - rightNumber;
  }
  return String(left ?? "").localeCompare(String(right ?? ""), undefined, { numeric: true, sensitivity: "base" });
}

export function applyExcelSort(rows, sort) {
  if (!sort?.columnKey || !sort.direction) {
    return rows;
  }
  const direction = sort.direction === "desc" ? -1 : 1;
  return [...rows].sort((left, right) => {
    const result = compareExcelCellValues(left.cells?.[sort.columnKey], right.cells?.[sort.columnKey]);
    return result * direction;
  });
}

export function getPreviewColumns(preview) {
  if (!Array.isArray(preview?.columnDefs)) {
    return [];
  }
  return preview.columnDefs.filter((column) => !column?.format?.hidden);
}

export function getPreviewRows(preview) {
  if (!Array.isArray(preview?.sampleRows)) {
    return [];
  }
  return preview.sampleRows.filter((row) => !row?.format?.hidden);
}

export function formatValue(value, column = null) {
  if (value === null || value === undefined) {
    return "";
  }
  const format = column?.format || {};
  const number = typeof value === "number" ? value : Number(value);
  if (format.numberFormat === "general") return String(value);
  if (typeof value === "number" && Number.isFinite(value) && format.numberFormat) {
    if (format.numberFormat === "0.00%") return `${(value * 100).toFixed(2)}%`;
    if (format.numberFormat === "0") return value.toFixed(0);
    if (format.numberFormat === "0.00") return value.toFixed(2);
    if (format.numberFormat === "#,##0.00") return new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value);
  }
  if (!Number.isNaN(number)) {
    if (format.kind === "percent") {
      return `${Number.isInteger(number * 100) ? number * 100 : (number * 100).toFixed(2)}%`;
    }
    if (format.kind === "currency") {
      return new Intl.NumberFormat(undefined, {
        style: "currency",
        currency: "USD",
        currencyDisplay: "narrowSymbol",
        maximumFractionDigits: 2,
      }).format(number);
    }
    if (format.kind === "number") {
      return new Intl.NumberFormat(undefined, {
        maximumFractionDigits: 4,
      }).format(number);
    }
  }
  return String(value);
}

export function renderCellValue(table, row, column, value) {
  const formattedValue = formatValue(value, column);
  const wrapText = isExcelWrapText(column);
  const explicitRowHeight = Number(row?.format?.heightPx);
  const hasExplicitRowHeight = Number.isFinite(explicitRowHeight) && explicitRowHeight > 0;
  const displayClassName = [
    "excel-cell-display",
    wrapText ? "excel-cell-display-wrap" : "excel-cell-display-single-line",
    wrapText && hasExplicitRowHeight ? "excel-cell-display-wrap-explicit-height" : "",
  ].filter(Boolean).join(" ");
  const displayStyle = wrapText
    ? hasExplicitRowHeight
      ? { maxHeight: `${Math.max(0, explicitRowHeight - 11)}px` }
      : {
          "--excel-wrap-max-lines": GRID_AUTO_WRAP_MAX_LINES,
          "--excel-wrap-content-max-height": `${GRID_MAX_AUTO_ROW_HEIGHT_PX - 12}px`,
        }
    : undefined;
  const displayTitle = formattedValue || undefined;
  const hyperlink = getCellHyperlink(table, row, column);
  const href = getSafeHyperlinkHref(hyperlink, table);
  const hyperlinkDisplayHint = getHyperlinkDisplayHint(hyperlink);
  const isInternalLink = href?.startsWith("#");
  const textContent = href ? (
    <a
      className="excel-cell-link"
      href={href}
      rel={isInternalLink ? undefined : "noreferrer"}
      target={isInternalLink ? undefined : "_blank"}
      title={hyperlink?.tooltip || hyperlink?.target || hyperlink?.location || undefined}
      onMouseDown={(event) => event.stopPropagation()}
      onClick={(event) => event.stopPropagation()}
    >
      {formattedValue || hyperlink?.target || hyperlink?.location || href}
    </a>
  ) : hyperlinkDisplayHint ? (
    <span
      className="excel-cell-link excel-cell-link-disabled"
      title={`${hyperlinkDisplayHint}: ${hyperlink?.target || hyperlink?.location || ""}`.trim()}
    >
      {formattedValue || hyperlink?.target || hyperlink?.location || hyperlinkDisplayHint}
    </span>
  ) : (
    formattedValue
  );
  const commentPreview = getCellCommentPreview(getCellComment(table, row, column));
  const thumbnail = getCellImageThumbnail(getCellImages(table, row, column));
  const chartPreview = getCellChartPreview(getCellCharts(table, row, column));
  const pivotTablePreview = getCellPivotTablePreview(getCellPivotTables(table, row, column));
  if (!commentPreview && !thumbnail && !chartPreview && !pivotTablePreview) {
    return (
      <span className={displayClassName} style={displayStyle} title={displayTitle}>
        {textContent}
      </span>
    );
  }
  return (
    <span className={displayClassName} style={displayStyle} title={displayTitle}>
      <span className="excel-cell-content-with-object">
        {commentPreview ? (
          <span className="excel-cell-comment-summary">
            <span className="excel-cell-comment-type">Note</span>
            {commentPreview.author ? <span className="excel-cell-comment-author">{commentPreview.author}</span> : null}
            <span className="excel-cell-comment-text">{commentPreview.text}</span>
          </span>
        ) : null}
        {thumbnail ? (
          <img
            alt={`Excel image ${thumbnail.ref || ""}`.trim()}
            className="excel-cell-image-thumbnail"
            src={thumbnail.thumbnailDataUrl}
          />
        ) : null}
        {chartPreview ? (
          <span className="excel-cell-chart-summary">
            <span className="excel-cell-chart-type">{formatChartTypeLabel(chartPreview.chartType)}</span>
            {chartPreview.title ? <span className="excel-cell-chart-title">{chartPreview.title}</span> : null}
            {Number.isFinite(Number(chartPreview.seriesCount)) ? (
              <span className="excel-cell-chart-series">{chartPreview.seriesCount} series</span>
            ) : null}
          </span>
        ) : null}
        {pivotTablePreview ? (
          <span className="excel-cell-pivot-summary">
            <span className="excel-cell-pivot-type">Pivot</span>
            {pivotTablePreview.name ? <span className="excel-cell-pivot-name">{pivotTablePreview.name}</span> : null}
            {Number.isFinite(Number(pivotTablePreview.fieldCount)) ? (
              <span className="excel-cell-pivot-fields">{pivotTablePreview.fieldCount} fields</span>
            ) : null}
          </span>
        ) : null}
        {formattedValue || href ? <span className="excel-cell-object-text">{textContent}</span> : null}
      </span>
    </span>
  );
}
