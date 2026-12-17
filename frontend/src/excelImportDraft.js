export function buildExcelImportSheetOption(draft) {
  if (!draft) {
    return {};
  }
  const option = {};
  ["headerRow", "startRow", "endRow", "startCol", "endCol", "skipRows"].forEach((key) => {
    if (draft[key] !== undefined && draft[key] !== null && draft[key] !== "") {
      option[key] = draft[key];
    }
  });
  if (Array.isArray(draft.columnTypes) && draft.columnTypes.length) {
    option.columnTypes = draft.columnTypes;
  }
  if (draft.mergeCellStrategy) {
    option.mergeCellStrategy = draft.mergeCellStrategy;
  }
  if (draft.sheetTableName && String(draft.sheetTableName).trim()) {
    option.tableName = String(draft.sheetTableName).trim();
  }
  return option;
}

export function saveCurrentExcelImportSheetOption(draft) {
  if (!draft?.sheetName) {
    return draft;
  }
  return {
    ...draft,
    sheetOptions: {
      ...(draft.sheetOptions || {}),
      [draft.sheetName]: buildExcelImportSheetOption(draft),
    },
  };
}

export function applyExcelImportSheetOption(draft, sheetName, selectedSheetNames) {
  const option = draft?.sheetOptions?.[sheetName] || {};
  return {
    ...draft,
    sheetName,
    selectedSheetNames: selectedSheetNames || [sheetName],
    headerRow: option.headerRow ?? 1,
    startRow: option.startRow,
    endRow: option.endRow,
    startCol: option.startCol,
    endCol: option.endCol,
    skipRows: option.skipRows ?? 0,
    columnTypes: option.columnTypes || [],
    mergeCellStrategy: option.mergeCellStrategy || "preserveEmpty",
    sheetTableName: option.tableName || "",
  };
}

export function getExcelImportDecisionKey(draft) {
  if (!draft) {
    return "";
  }
  const savedDraft = saveCurrentExcelImportSheetOption(draft);
  const selectedSheetNames = Array.isArray(savedDraft.selectedSheetNames)
    ? savedDraft.selectedSheetNames
    : [];
  const selectedOptions = {};
  selectedSheetNames.forEach((sheetName) => {
    selectedOptions[sheetName] = savedDraft.sheetOptions?.[sheetName] || {};
  });
  return JSON.stringify({
    workbookMode: savedDraft.workbookMode,
    filename: savedDraft.file?.name || "",
    size: savedDraft.file?.size || 0,
    tableName: String(savedDraft.tableName || "").trim(),
    selectedSheetNames,
    selectedOptions,
    sheetSelectionConfirmed: Boolean(savedDraft.sheetSelectionConfirmed),
  });
}
