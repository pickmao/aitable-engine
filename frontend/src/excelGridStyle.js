import { getAutoFilter } from "./excelTableModel.js";

export function isHexColor(value) {
  return typeof value === "string" && /^#[0-9A-Fa-f]{6}$/.test(value);
}

export const FONT_FAMILY_BY_EXCEL_NAME = {
  arial: 'Arial, "Helvetica Neue", sans-serif',
  calibri: 'Calibri, "Segoe UI", sans-serif',
  cambria: 'Cambria, Georgia, serif',
  georgia: 'Georgia, "Times New Roman", serif',
  "microsoft yahei": '"Microsoft YaHei", "PingFang SC", sans-serif',
  "microsoft yahei ui": '"Microsoft YaHei UI", "Microsoft YaHei", sans-serif',
  simhei: 'SimHei, "Microsoft YaHei", sans-serif',
  simsun: 'SimSun, "Songti SC", serif',
  "times new roman": '"Times New Roman", Times, serif',
  verdana: 'Verdana, Geneva, sans-serif',
};

export function getSafeFontFamily(value) {
  if (typeof value !== "string") {
    return null;
  }
  return FONT_FAMILY_BY_EXCEL_NAME[value.trim().toLowerCase()] || null;
}

export function getBorderSideCss(value) {
  if (!value || typeof value !== "object") {
    return null;
  }
  const style = value.style;
  const widthPx = Number(value.widthPx);
  const color = value.color;
  if (!["solid", "dashed", "dotted", "double"].includes(style)) {
    return null;
  }
  if (!Number.isInteger(widthPx) || widthPx < 1 || widthPx > 4) {
    return null;
  }
  if (!isHexColor(color)) {
    return null;
  }
  return `${widthPx}px ${style} ${color}`;
}

export function getDiagonalBorderImage(value, direction) {
  if (!value || typeof value !== "object") {
    return null;
  }
  const widthPx = Number(value.widthPx);
  const color = value.color;
  if (!Number.isInteger(widthPx) || widthPx < 1 || widthPx > 4 || !isHexColor(color)) {
    return null;
  }
  const lineWidth = Math.max(1, Math.min(3, widthPx));
  const angle = direction === "up" ? "45deg" : "135deg";
  return `linear-gradient(${angle}, transparent calc(50% - ${lineWidth}px), ${color} calc(50% - ${lineWidth}px), ${color} calc(50% + ${lineWidth}px), transparent calc(50% + ${lineWidth}px))`;
}

export function getFillPatternStyle(value) {
  if (!value || typeof value !== "object") {
    return null;
  }
  const type = value.type;
  const fgColor = value.fgColor;
  const bgColor = value.bgColor;
  if (!isHexColor(fgColor) || !isHexColor(bgColor)) {
    return null;
  }
  const patternByType = {
    "diagonal-down": `repeating-linear-gradient(135deg, ${fgColor} 0 1px, ${bgColor} 1px 6px)`,
    "diagonal-up": `repeating-linear-gradient(45deg, ${fgColor} 0 1px, ${bgColor} 1px 6px)`,
    dots: `radial-gradient(${fgColor} 1px, ${bgColor} 1px)`,
    grid: `repeating-linear-gradient(0deg, ${fgColor} 0 1px, transparent 1px 8px), repeating-linear-gradient(90deg, ${fgColor} 0 1px, ${bgColor} 1px 8px)`,
    horizontal: `repeating-linear-gradient(0deg, ${fgColor} 0 1px, ${bgColor} 1px 6px)`,
    trellis: `repeating-linear-gradient(45deg, ${fgColor} 0 1px, transparent 1px 8px), repeating-linear-gradient(135deg, ${fgColor} 0 1px, ${bgColor} 1px 8px)`,
    vertical: `repeating-linear-gradient(90deg, ${fgColor} 0 1px, ${bgColor} 1px 6px)`,
  };
  const backgroundImage = patternByType[type];
  if (!backgroundImage) {
    return null;
  }
  return {
    backgroundColor: bgColor,
    backgroundImage,
    backgroundSize: type === "dots" ? "8px 8px" : undefined,
  };
}

export function getColumnWidthStyle(column) {
  const widthPx = Number(column?.format?.widthPx);
  const horizontalAlign = column?.format?.horizontalAlign;
  const verticalAlign = column?.format?.verticalAlign;
  const textColor = column?.format?.textColor;
  const backgroundColor = column?.format?.backgroundColor;
  const fillPattern = getFillPatternStyle(column?.format?.fillPattern);
  const fontWeight = column?.format?.fontWeight;
  const fontStyle = column?.format?.fontStyle;
  const fontSizePx = Number(column?.format?.fontSizePx);
  const fontFamily = getSafeFontFamily(column?.format?.fontFamily);
  const textDecoration = Array.isArray(column?.format?.textDecoration)
    ? column.format.textDecoration
    : [];
  const border = column?.format?.border || {};
  const style = {};
  if (widthPx && !Number.isNaN(widthPx)) {
    style.width = `${widthPx}px`;
    style.minWidth = `${widthPx}px`;
    style.maxWidth = `${Math.max(widthPx, 80)}px`;
  }
  if (["left", "center", "right"].includes(horizontalAlign)) {
    style.textAlign = horizontalAlign;
  }
  if (["top", "middle", "bottom"].includes(verticalAlign)) {
    style.verticalAlign = verticalAlign;
  }
  if (isHexColor(textColor)) {
    style.color = textColor;
  }
  if (isHexColor(backgroundColor)) {
    style.backgroundColor = backgroundColor;
  }
  const backgroundImages = [];
  const backgroundSizes = [];
  if (fillPattern) {
    style.backgroundColor = fillPattern.backgroundColor;
    backgroundImages.push(fillPattern.backgroundImage);
    backgroundSizes.push(fillPattern.backgroundSize || "auto");
  }
  if (fontWeight === "bold") {
    style.fontWeight = "700";
  }
  if (fontWeight === "normal") style.fontWeight = "400";
  if (fontStyle === "italic") {
    style.fontStyle = "italic";
  }
  if (fontStyle === "normal") style.fontStyle = "normal";
  if (!Number.isNaN(fontSizePx) && fontSizePx >= 8 && fontSizePx <= 48) {
    style.fontSize = `${fontSizePx}px`;
  }
  if (fontFamily) {
    style.fontFamily = fontFamily;
  }
  const textDecorationValue = textDecoration
    .filter((value) => ["underline", "line-through"].includes(value))
    .join(" ");
  if (textDecorationValue) {
    style.textDecoration = textDecorationValue;
  }
  if (Array.isArray(column?.format?.textDecoration) && !textDecorationValue) style.textDecoration = "none";
  const borderTop = getBorderSideCss(border.top);
  const borderRight = getBorderSideCss(border.right);
  const borderBottom = getBorderSideCss(border.bottom);
  const borderLeft = getBorderSideCss(border.left);
  if (borderTop) {
    style.borderTop = borderTop;
  }
  if (borderRight) {
    style.borderRight = borderRight;
  }
  if (borderBottom) {
    style.borderBottom = borderBottom;
  }
  if (borderLeft) {
    style.borderLeft = borderLeft;
  }
  const diagonalUp = getDiagonalBorderImage(border.diagonalUp, "up");
  const diagonalDown = getDiagonalBorderImage(border.diagonalDown, "down");
  if (diagonalUp) {
    backgroundImages.unshift(diagonalUp);
    backgroundSizes.unshift("auto");
  }
  if (diagonalDown) {
    backgroundImages.unshift(diagonalDown);
    backgroundSizes.unshift("auto");
  }
  if (backgroundImages.length) {
    style.backgroundImage = backgroundImages.join(", ");
    style.backgroundSize = backgroundSizes.join(", ");
  }
  return Object.keys(style).length ? style : undefined;
}

export const GRID_HEADER_HEIGHT_PX = 41;
export const GRID_ROW_HEADER_WIDTH_PX = 104;
export const GRID_DEFAULT_ROW_HEIGHT_PX = 41;
export const GRID_DEFAULT_COLUMN_WIDTH_PX = 132;
export const GRID_MIN_COLUMN_WIDTH_PX = 80;
export const GRID_MAX_COLUMN_WIDTH_PX = 640;
export const GRID_MIN_ROW_HEIGHT_PX = 32;
export const GRID_MAX_ROW_HEIGHT_PX = 320;
export const GRID_AUTO_WRAP_MAX_LINES = 3;
export const GRID_MAX_AUTO_ROW_HEIGHT_PX = 72;

export function isExcelWrapText(column) {
  return column?.format?.wrapText === true;
}

export function getFreezePane(table) {
  return table?.view?.excel?.freezePane || table?.meta?.excel?.freezePane || null;
}

export function getColumnRenderWidth(column) {
  const widthPx = Number(column?.format?.widthPx);
  return widthPx && !Number.isNaN(widthPx) ? Math.max(widthPx, 80) : GRID_DEFAULT_COLUMN_WIDTH_PX;
}

export function getRowRenderHeight(row) {
  const heightPx = Number(row?.format?.heightPx);
  return heightPx && !Number.isNaN(heightPx) ? heightPx : GRID_DEFAULT_ROW_HEIGHT_PX;
}

export function mergeCellStyles(...styles) {
  const merged = {};
  for (const style of styles) {
    if (style) {
      Object.assign(merged, style);
    }
  }
  return Object.keys(merged).length ? merged : undefined;
}

export function getFrozenColumnLeft(columns, columnIndex, rowHeaderWidth = GRID_ROW_HEADER_WIDTH_PX) {
  return columns.slice(0, columnIndex).reduce(
    (left, column) => left + getColumnRenderWidth(column),
    rowHeaderWidth,
  );
}

export function getFrozenRowTop(rows, rowIndex, headerHeight = GRID_HEADER_HEIGHT_PX) {
  return rows.slice(0, rowIndex).reduce(
    (top, row) => top + getRowRenderHeight(row),
    headerHeight,
  );
}

export function getFrozenCellStyle({
  table,
  columns,
  rows = [],
  columnIndex = -1,
  rowIndex = -1,
  isHeader = false,
  isRowHeader = false,
  hasRowHeader = true,
  headerHeight = GRID_HEADER_HEIGHT_PX, rowHeaderWidth = GRID_ROW_HEADER_WIDTH_PX, rowSizes = null, columnSizes = null,
}) {
  const freezePane = getFreezePane(table);
  if (!freezePane) {
    return undefined;
  }
  const frozenColumns = Math.max(0, Number(freezePane.frozenColumns) || 0);
  const frozenRows = Math.max(0, Number(freezePane.frozenRows) || 0);
  const freezesColumn = !isRowHeader && columnIndex >= 0 && columnIndex < frozenColumns;
  const freezesRow = !isHeader && rowIndex >= 0 && rowIndex < frozenRows;
  const style = {};

  if (isHeader && (frozenRows || frozenColumns)) {
    style.position = "sticky";
    style.top = "0px";
    style.zIndex = 4;
    style.backgroundColor = "#f5f7fb";
  }

  if (freezesColumn) {
    style.position = "sticky";
    style.left = `${columnSizes ? columnSizes.slice(0, columnIndex).reduce((sum, size) => sum + size, hasRowHeader ? rowHeaderWidth : 0) : getFrozenColumnLeft(columns, columnIndex, hasRowHeader ? rowHeaderWidth : 0)}px`;
    style.zIndex = freezesRow || isHeader ? 5 : 3;
    style.backgroundColor = style.backgroundColor || (isHeader ? "#f5f7fb" : "#ffffff");
  }

  if (freezesRow) {
    style.position = "sticky";
    style.top = `${rowSizes ? rowSizes.slice(0, rowIndex).reduce((sum, size) => sum + size, headerHeight) : getFrozenRowTop(rows, rowIndex, headerHeight)}px`;
    style.zIndex = freezesColumn || isRowHeader ? 5 : 4;
    style.backgroundColor = style.backgroundColor || (isRowHeader ? "#f5f7fb" : "#ffffff");
  }

  if (isHeader && freezesColumn) {
    style.top = "0px";
  }

  if (isRowHeader && freezesRow) {
    style.left = "0px";
  }

  return Object.keys(style).length ? style : undefined;
}

export function getRowHeightStyle(row) {
  const heightPx = Number(row?.format?.heightPx);
  if (!heightPx || Number.isNaN(heightPx)) {
    return undefined;
  }
  return {
    height: `${heightPx}px`,
  };
}

export function getHiddenColumnCount(table) {
  if (!Array.isArray(table?.columns)) {
    return 0;
  }
  return table.columns.filter((column) => column?.format?.hidden).length;
}

export function getHiddenRowCount(table) {
  if (!Array.isArray(table?.rows)) {
    return 0;
  }
  return table.rows.filter((row) => row?.format?.hidden).length;
}

export function getFreezePaneLabel(table) {
  const freezePane = getFreezePane(table);
  if (!freezePane) {
    return "";
  }
  const parts = [];
  if (freezePane.frozenRows) {
    parts.push(`${freezePane.frozenRows} frozen row${freezePane.frozenRows > 1 ? "s" : ""}`);
  }
  if (freezePane.frozenColumns) {
    parts.push(`${freezePane.frozenColumns} frozen col${freezePane.frozenColumns > 1 ? "s" : ""}`);
  }
  return parts.join(" · ");
}

export function getAutoFilterLabel(table) {
  const autoFilter = getAutoFilter(table);
  if (!autoFilter?.ref) {
    return "";
  }
  return `filter ${autoFilter.ref}`;
}
