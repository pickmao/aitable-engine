export function getOrderedColumns(table) {
  if (!table) {
    return [];
  }

  const columns = Array.isArray(table.columns) ? table.columns : [];
  const order = Array.isArray(table.columnOrder) ? table.columnOrder : [];
  if (!order.length) {
    return columns.filter((column) => !column?.format?.hidden);
  }

  const byId = new Map(columns.map((column) => [column.id, column]));
  return order.map((columnId) => byId.get(columnId)).filter((column) => column && !column.format?.hidden);
}

export function getCellMap(table) {
  if (!table || !Array.isArray(table.rows)) {
    return new Map();
  }

  return new Map(table.rows.map((row) => [row.id, row.cells || {}]));
}

export function getVisibleRows(table) {
  if (!Array.isArray(table?.rows)) {
    return [];
  }
  return table.rows.filter((row) => !row?.format?.hidden);
}

export function getAutoFilter(table) {
  return table?.view?.excel?.autoFilter || table?.meta?.excel?.autoFilter || null;
}

export function getExcelDataRange(table) {
  return table?.view?.excel?.dataRange || table?.meta?.excel?.dataRange || null;
}

export function getMergedCells(table) {
  const nativeMerges = Array.isArray(table?.merges) ? table.merges : [];
  const importedMerges = table?.view?.excel?.mergedCells || table?.meta?.excel?.mergedCells;
  return [...nativeMerges, ...(Array.isArray(importedMerges) ? importedMerges : [])];
}

export function getExcelHyperlinks(table) {
  const hyperlinks = table?.view?.excel?.hyperlinks || table?.meta?.excel?.hyperlinks;
  return Array.isArray(hyperlinks) ? hyperlinks : [];
}

export function getExcelDataValidations(table) {
  const validations = table?.view?.excel?.dataValidations || table?.meta?.excel?.dataValidations;
  return Array.isArray(validations) ? validations : [];
}

export function getExcelComments(table) {
  const comments = table?.view?.excel?.comments || table?.meta?.excel?.comments;
  return Array.isArray(comments) ? comments : [];
}

export function getExcelImages(table) {
  const images = table?.view?.excel?.images || table?.meta?.excel?.images;
  return Array.isArray(images) ? images : [];
}

export function getExcelCharts(table) {
  const charts = table?.view?.excel?.charts || table?.meta?.excel?.charts;
  return Array.isArray(charts) ? charts : [];
}

export function getExcelPivotTables(table) {
  const pivotTables = table?.view?.excel?.pivotTables || table?.meta?.excel?.pivotTables;
  return Array.isArray(pivotTables) ? pivotTables : [];
}

export function getCellHyperlink(table, row, column) {
  return getExcelHyperlinks(table).find(
    (hyperlink) => hyperlink?.rowId === row?.id && hyperlink?.columnKey === column?.key,
  );
}

export function getCellComment(table, row, column) {
  return getExcelComments(table).find(
    (comment) => comment?.rowId === row?.id && comment?.columnKey === column?.key,
  );
}

export function getCellImages(table, row, column) {
  return getExcelImages(table).filter((image) => image?.rowId === row?.id && image?.columnKey === column?.key);
}

export function getCellCharts(table, row, column) {
  return getExcelCharts(table).filter((chart) => chart?.rowId === row?.id && chart?.columnKey === column?.key);
}

export function getCellPivotTables(table, row, column) {
  return getExcelPivotTables(table).filter(
    (pivotTable) => pivotTable?.rowId === row?.id && pivotTable?.columnKey === column?.key,
  );
}

export function getExcelCellDomId(table, rowId, columnKey) {
  const sheetName = table?.meta?.excel?.sheetName || table?.view?.excel?.sheetName || "sheet";
  return `excel-cell-${encodeURIComponent(sheetName)}-${encodeURIComponent(rowId)}-${encodeURIComponent(columnKey)}`;
}

export function getSafeHyperlinkHref(hyperlink, table) {
  const internalTarget = hyperlink?.internalTarget;
  if (internalTarget?.isCurrentSheet && internalTarget?.rowId && internalTarget?.columnKey) {
    return `#${getExcelCellDomId(table, internalTarget.rowId, internalTarget.columnKey)}`;
  }
  if (internalTarget && !internalTarget.isCurrentSheet) {
    return null;
  }
  if (hyperlink?.safeToOpen === false) {
    return null;
  }
  const rawTarget = String(hyperlink?.target || "").trim();
  if (rawTarget) {
    try {
      const url = new URL(rawTarget);
      if (["http:", "https:", "mailto:", "tel:"].includes(url.protocol)) {
        return url.href;
      }
    } catch {
      return null;
    }
  }
  const location = String(hyperlink?.location || "").trim();
  return location ? `#${encodeURIComponent(location)}` : null;
}

export function getHyperlinkDisplayHint(hyperlink) {
  if (!hyperlink || hyperlink.safeToOpen !== false) {
    return "";
  }
  if (hyperlink.unsupportedReason === "local_file_link") {
    return "Imported local file link";
  }
  if (hyperlink.unsupportedReason === "relative_file_link") {
    return "Imported relative file link";
  }
  if (hyperlink.unsupportedReason === "unsupported_protocol") {
    return "Imported unsupported link";
  }
  if (hyperlink.unsupportedReason === "cross_sheet_internal_link") {
    return "Imported cross-sheet link";
  }
  return "Imported link";
}

export function getExcelRowIndex(table, row, rowIndex) {
  const dataRange = getExcelDataRange(table);
  const ordinal = Number(String(row?.id || "").replace(/^row_/, ""));
  if (Number.isFinite(ordinal) && ordinal > 0 && dataRange?.startRow) {
    return Number(dataRange.startRow) + ordinal - 1;
  }
  return dataRange?.startRow ? Number(dataRange.startRow) + rowIndex : rowIndex + 1;
}

export function getExcelColumnIndex(table, column, columnIndex) {
  const dataRange = getExcelDataRange(table);
  const ordinal = Number(String(column?.id || "").replace(/^col_/, ""));
  if (Number.isFinite(ordinal) && ordinal > 0 && dataRange?.startCol) {
    return Number(dataRange.startCol) + ordinal - 1;
  }
  return dataRange?.startCol ? Number(dataRange.startCol) + columnIndex : columnIndex + 1;
}

export function getCellDataValidation(table, row, column, rowIndex, columnIndex) {
  const excelRow = getExcelRowIndex(table, row, rowIndex);
  const excelCol = getExcelColumnIndex(table, column, columnIndex);
  return getExcelDataValidations(table).find((validation) =>
    (validation?.regions || []).some(
      (region) =>
        excelRow >= Number(region.startRow) &&
        excelRow <= Number(region.endRow) &&
        excelCol >= Number(region.startCol) &&
        excelCol <= Number(region.endCol),
    ),
  );
}

export function formatDataValidationTitle(validation) {
  if (!validation) {
    return undefined;
  }
  const parts = [`Excel validation: ${validation.type || "custom"}`];
  if (Array.isArray(validation.options) && validation.options.length) {
    parts.push(`Options: ${validation.options.slice(0, 8).join(", ")}`);
  } else if (validation.formula1) {
    parts.push(`Rule: ${validation.formula1}`);
  }
  if (validation.prompt) {
    parts.push(validation.prompt);
  }
  if (validation.error) {
    parts.push(validation.error);
  }
  const unsupportedSource = formatDataValidationUnsupportedSource(validation.unsupportedSource);
  if (unsupportedSource) {
    parts.push(unsupportedSource);
  }
  return parts.join("\n");
}

export function formatDataValidationUnsupportedSource(source) {
  if (!source || typeof source !== "object") {
    return "";
  }
  if (source.type === "externalWorkbook") {
    const workbook = source.workbook ? `[${source.workbook}]` : "";
    const sheet = source.sheetName || "";
    const ref = source.ref || "";
    return `Unsupported list source: external workbook ${workbook}${sheet}${ref ? `!${ref}` : ""}`;
  }
  if (source.type === "dynamicNamedRange") {
    const name = source.name || "named range";
    const formula = source.formula ? ` (${source.formula})` : "";
    return `Unsupported list source: dynamic named range ${name}${formula}`;
  }
  if (source.type === "dynamicIndirect") {
    const formula = source.formula ? ` ${source.formula}` : "";
    const reason = source.reason ? ` (${source.reason})` : "";
    return `Unsupported list source: dynamic INDIRECT${formula}${reason}`;
  }
  if (source.type === "unresolvedIndirect") {
    const reference = source.reference || source.formula || "reference";
    return `Unsupported list source: unresolved INDIRECT reference ${reference}`;
  }
  return `Unsupported list source: ${source.type || "unknown"}`;
}

export function getDataValidationOptions(validation) {
  return Array.isArray(validation?.options)
    ? validation.options.map((option) => String(option)).filter((option) => option.length)
    : [];
}
