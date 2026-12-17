import {
  GRID_DEFAULT_COLUMN_WIDTH_PX,
  GRID_DEFAULT_ROW_HEIGHT_PX,
  GRID_MAX_COLUMN_WIDTH_PX,
  GRID_MAX_ROW_HEIGHT_PX,
  GRID_MIN_COLUMN_WIDTH_PX,
  GRID_MIN_ROW_HEIGHT_PX,
} from "./excelGridStyle.js";


export function getGridResizeLimits(kind) {
  if (kind === "column") {
    return {
      min: GRID_MIN_COLUMN_WIDTH_PX,
      max: GRID_MAX_COLUMN_WIDTH_PX,
      fallback: GRID_DEFAULT_COLUMN_WIDTH_PX,
    };
  }
  return {
    min: GRID_MIN_ROW_HEIGHT_PX,
    max: GRID_MAX_ROW_HEIGHT_PX,
    fallback: GRID_DEFAULT_ROW_HEIGHT_PX,
  };
}

export function clampGridResizeValue(kind, value) {
  const limits = getGridResizeLimits(kind);
  const numeric = Number(value);
  const rounded = Number.isFinite(numeric) ? Math.round(numeric) : limits.fallback;
  return Math.min(limits.max, Math.max(limits.min, rounded));
}

export function getGridResizeValue(kind, item) {
  const rawValue = kind === "column"
    ? item?.format?.widthPx
    : item?.format?.heightPx;
  const numeric = Number(rawValue);
  if (Number.isFinite(numeric) && numeric > 0) {
    return clampGridResizeValue(kind, numeric);
  }
  return getGridResizeLimits(kind).fallback;
}

export function buildGridResizeOperation(kind, targetId, value) {
  const size = clampGridResizeValue(kind, value);
  if (kind === "column") {
    return {
      op: "resize_column",
      target: { by: "id", value: targetId },
      width_px: size,
    };
  }
  return {
    op: "resize_row",
    target: { by: "id", value: targetId },
    height_px: size,
  };
}
