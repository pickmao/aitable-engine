import { getColumnLabel } from "../tableInteraction.js";

export function formulaLookup(sheet) {
  if (!sheet?.formulaCount || !sheet.rowIds || !sheet.columnIds || !sheet.dataRange) return () => null;
  const rows = new Map(sheet.rowIds.map((id, i) => [id, sheet.dataRange.startRow + i]));
  const columns = new Map(sheet.columnIds.map((id, i) => [id, getColumnLabel(sheet.dataRange.startCol - 1 + i)]));
  return (rowId, columnId) => {
    if (!rows.has(rowId) || !columns.has(columnId)) return null;
    const address = columns.get(columnId) + rows.get(rowId);
    return sheet.formulas?.[address] || null;
  };
}

const root = "/api/v2/workbooks";
const path = (id) => root + "/" + encodeURIComponent(id);

export function workbookClient(request, requestBlob) {
  return {
    list: (workspace) => request(root + "?" + new URLSearchParams({ workspaceId: workspace })),
    inspect: (id) => request(path(id) + "/compatibility"),
    rename: (id, name) => request(path(id), { method: "PATCH", body: JSON.stringify({ name }) }),
    export: (id, file) => {
      const body = new FormData();
      body.append("file", file);
      return requestBlob(path(id) + "/export.xlsx", { method: "POST", body });
    },
  };
}

export function getWorkbooks(response) {
  if (!response?.enabled || !Array.isArray(response.workbooks)) return [];
  return response.workbooks.filter((book) => !book.legacy && book.sheets?.length);
}

export function workbookError(response, fallback) {
  const detail = response?.payload?.detail ?? response?.detail;
  return (typeof detail === "string" ? detail : detail?.message) || response?.message || fallback;
}
