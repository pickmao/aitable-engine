export function sanitizeExcelExportFilename(value, fallback = "table-export.xlsx") {
  const sanitized = String(value || "")
    .replace(/[<>:"/\\|?*\u0000-\u001f]/g, "_")
    .replace(/\s+/g, " ")
    .replace(/^[. ]+/g, "")
    .replace(/[. ]+$/g, "")
    .trim();
  return sanitized || fallback;
}

export function parseExcelExportFilename(contentDisposition, fallback = "table-export.xlsx") {
  const header = String(contentDisposition || "");
  const encodedMatch = header.match(/filename\*\s*=\s*UTF-8''([^;]+)/i);
  if (encodedMatch) {
    try {
      return sanitizeExcelExportFilename(decodeURIComponent(encodedMatch[1].trim()), fallback);
    } catch {
      // Fall through to the ASCII filename.
    }
  }
  const quotedMatch = header.match(/filename\s*=\s*"([^"]+)"/i);
  if (quotedMatch) {
    return sanitizeExcelExportFilename(quotedMatch[1], fallback);
  }
  const plainMatch = header.match(/filename\s*=\s*([^;]+)/i);
  return sanitizeExcelExportFilename(plainMatch?.[1]?.trim(), fallback);
}

export function canExportExcelForRole({ role, isGuest = false } = {}) {
  return !isGuest && (role === "owner" || role === "editor");
}

export function formatExcelExportError(error, lang = "zh") {
  const type = error?.errorType || error?.payload?.data?.error?.type;
  const messages = {
    export_too_large: [
      "表格超过即时导出限制（最多 5000 行、100 列）。",
      "The table exceeds the immediate export limit (5,000 rows and 100 columns).",
    ],
    empty_table_schema: ["表格没有可导出的列。", "The table has no columns to export."],
    permission_denied: ["只有所有者和可编辑成员可以导出。", "Only owners and editors can export."],
    guest_restricted: ["访客体验暂不开放 Excel 导出。", "Excel export is unavailable in guest mode."],
    table_not_found: ["表格不存在或已失效。", "The table no longer exists."],
    formula_evaluation_failed: ["公式计算失败，暂时无法导出。", "Formula evaluation failed, so the table cannot be exported."],
  };
  if (messages[type]) {
    return messages[type][lang === "zh" ? 0 : 1];
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return lang === "zh" ? "Excel 导出失败。" : "Excel export failed.";
}

export function triggerExcelBlobDownload(
  blob,
  filename,
  {
    documentObject = globalThis.document,
    urlObject = globalThis.URL,
    schedule = globalThis.setTimeout,
  } = {},
) {
  if (!blob || !documentObject || !urlObject?.createObjectURL) {
    throw new Error("Browser download APIs are unavailable.");
  }
  const objectUrl = urlObject.createObjectURL(blob);
  const anchor = documentObject.createElement("a");
  anchor.href = objectUrl;
  anchor.download = sanitizeExcelExportFilename(filename);
  anchor.style.display = "none";
  documentObject.body.appendChild(anchor);
  try {
    anchor.click();
  } finally {
    anchor.remove();
    schedule(() => urlObject.revokeObjectURL(objectUrl), 1000);
  }
  return objectUrl;
}
