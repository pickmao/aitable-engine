import { getAutoFilter } from "./excelTableModel.js";
import { getAutoFilterColumns } from "./excelGridData.jsx";

export function formatExcelWarningSummaryValue(value) {
  if (Array.isArray(value)) {
    const preview = value
      .slice(0, 6)
      .map((item) => (item && typeof item === "object" ? JSON.stringify(item) : String(item)))
      .join(", ");
    return `${preview}${value.length > 6 ? "..." : ""}`;
  }
  if (value && typeof value === "object") {
    return Object.entries(value)
      .filter(([, nestedValue]) => nestedValue !== undefined && nestedValue !== null && nestedValue !== "")
      .map(([nestedKey, nestedValue]) => `${nestedKey} ${formatExcelWarningSummaryValue(nestedValue)}`)
      .join("; ");
  }
  return String(value);
}

export function formatExcelWarningSummary(summary) {
  if (!summary || typeof summary !== "object") {
    return "";
  }
  return Object.entries(summary)
    .filter(([, value]) => value !== undefined && value !== null && value !== "")
    .map(([key, value]) => `${key}: ${formatExcelWarningSummaryValue(value)}`)
    .join("; ");
}

export function truncateExcelStatusText(text, maxLength = 220) {
  const value = String(text || "");
  if (value.length <= maxLength) {
    return value;
  }
  return `${value.slice(0, maxLength - 3)}...`;
}

export function formatExcelImportWarningsStatus(warnings, warningSummary) {
  const warningList = Array.isArray(warnings) ? warnings : [];
  const warningCount = Number(warningSummary?.count ?? warningList.length);
  if (!warningCount) {
    return "";
  }
  const warningPreview = warningList
    .slice(0, 3)
    .map((warning) => {
      const summaryText = formatExcelWarningSummary(warning?.detail?.summary);
      const label = warning?.type || "warning";
      return summaryText ? `${label} (${summaryText})` : label;
    })
    .join("; ");
  const suffix = warningList.length > 3 ? "; ..." : "";
  return warningPreview
    ? `${warningCount} warning(s): ${truncateExcelStatusText(`${warningPreview}${suffix}`)}`
    : `${warningCount} warning(s)`;
}

export function formatExcelImportResultStatus(data, importedTables) {
  const base = importedTables.length > 1
    ? `Excel workbook imported: ${importedTables.length} sheets.`
    : "Excel imported.";
  const warningText = formatExcelImportWarningsStatus(data?.warnings, data?.warningSummary);
  return warningText ? `${base} ${warningText}` : base;
}

export function formatExcelImportErrorStatus(envelope) {
  const error = envelope?.data?.error;
  const base = envelope?.message || error?.message || "Excel import failed";
  const reason = error?.reason ? ` (${error.reason})` : "";
  const summaryText = formatExcelWarningSummary(error?.detail?.summary);
  if (summaryText) {
    return truncateExcelStatusText(`${base}${reason}: ${summaryText}`);
  }
  return truncateExcelStatusText(`${base}${reason}`);
}

export function formatExcelWarningDetail(warning) {
  const detail = warning?.detail;
  if (!detail || typeof detail !== "object") {
    return "";
  }
  return Object.entries(detail)
    .filter(([, value]) => value !== undefined && value !== null && value !== "")
    .map(([key, value]) => {
      if (Array.isArray(value)) {
        const preview = value
          .slice(0, 8)
          .map((item) => (item && typeof item === "object" ? JSON.stringify(item) : String(item)))
          .join(", ");
        return `${key}: ${preview}${value.length > 8 ? "..." : ""}`;
      }
      if (value && typeof value === "object") {
        if (key === "summary") {
          const summaryText = formatExcelWarningSummary(value);
          return summaryText ? `${key}: ${summaryText}` : "";
        }
        return `${key}: ${JSON.stringify(value)}`;
      }
      return `${key}: ${value}`;
    })
    .join(" | ");
}

export function formatBytes(bytes) {
  const value = Number(bytes);
  if (!Number.isFinite(value) || value < 0) {
    return "";
  }
  if (value < 1024) {
    return `${value} B`;
  }
  if (value < 1024 * 1024) {
    return `${(value / 1024).toFixed(1)} KB`;
  }
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatExcelDiagnosticsItems(diagnostics, lang = "en") {
  if (!diagnostics || typeof diagnostics !== "object") {
    return [];
  }
  const zh = lang === "zh";
  const items = [];
  if (diagnostics.filename) {
    items.push(`${zh ? "文件" : "file"} ${diagnostics.filename}`);
  }
  const sizeLabel = formatBytes(diagnostics.fileSizeBytes);
  if (sizeLabel) {
    items.push(`${zh ? "大小" : "size"} ${sizeLabel}`);
  }
  if (diagnostics.sheetCount !== undefined) {
    items.push(zh ? `${diagnostics.sheetCount} 个工作表` : `${diagnostics.sheetCount} sheet${Number(diagnostics.sheetCount) === 1 ? "" : "s"}`);
  }
  if (diagnostics.rows !== undefined && diagnostics.columns !== undefined) {
    items.push(zh ? `${diagnostics.rows} 行 × ${diagnostics.columns} 列` : `${diagnostics.rows} rows x ${diagnostics.columns} cols`);
  }
  if (diagnostics.warningSummary?.count !== undefined) {
    items.push(zh ? `${diagnostics.warningSummary.count} 条提示` : `${diagnostics.warningSummary.count} warnings`);
  }
  if (diagnostics.importedSheetCount !== undefined || diagnostics.failedSheetCount !== undefined) {
    items.push(zh ? `导入 ${diagnostics.importedSheetCount || 0} / 失败 ${diagnostics.failedSheetCount || 0}` : `${diagnostics.importedSheetCount || 0} imported / ${diagnostics.failedSheetCount || 0} failed`);
  }
  const limits = diagnostics.limits;
  if (limits?.maxRows && limits?.maxColumns) {
    items.push(zh ? `上限 ${limits.maxRows} 行 × ${limits.maxColumns} 列` : `limit ${limits.maxRows} rows x ${limits.maxColumns} cols`);
  }
  return items;
}

export function buildExcelImportDiagnosticsPayload(draft) {
  const preview = draft?.preview || {};
  return {
    copiedAt: new Date().toISOString(),
    file: draft?.file
      ? {
          name: draft.file.name,
          size: draft.file.size,
          type: draft.file.type,
        }
      : null,
    selection: {
      tableName: draft?.tableName || "",
      sheetName: draft?.sheetName || "",
      sheetTableName: draft?.sheetTableName || "",
      selectedSheetNames: draft?.selectedSheetNames || [],
      headerRow: draft?.headerRow || 1,
      skipRows: draft?.skipRows || 0,
      startRow: draft?.startRow || null,
      endRow: draft?.endRow || null,
      startCol: draft?.startCol || null,
      endCol: draft?.endCol || null,
      mergeCellStrategy: draft?.mergeCellStrategy || "preserveEmpty",
      columnTypes: draft?.columnTypes || [],
    },
    preview: {
      rows: preview.rows,
      columns: preview.columns,
      sheets: preview.sheets || [],
      sheetSummaries: preview.sheetSummaries || [],
      headerRow: preview.headerRow,
      importRange: preview.importRange || null,
      dataRange: preview.dataRange || null,
      skipRows: preview.skipRows || 0,
      columnDefs: preview.columnDefs || [],
    },
    diagnostics: preview.diagnostics || null,
    warningSummary: preview.warningSummary || preview.diagnostics?.warningSummary || null,
    warnings: preview.warnings || [],
  };
}

export function formatImportedAutoFilterSummaries(table) {
  const autoFilter = getAutoFilter(table);
  const summaries = [];
  for (const filterColumn of autoFilter?.filterColumns || []) {
    const column = filterColumn.columnLetter ? `${filterColumn.columnLetter}` : `col ${filterColumn.colId}`;
    const values = Array.isArray(filterColumn.values) ? filterColumn.values : [];
    const totalValues = Number(filterColumn.valueCount || values.length);
    let valueLabel = values.length
      ? `${values.slice(0, 5).join(", ")}${totalValues > 5 ? "..." : ""}`
      : "";
    if (!valueLabel && Array.isArray(filterColumn.dateGroupItems) && filterColumn.dateGroupItems.length) {
      const dateItems = filterColumn.dateGroupItems.slice(0, 3).map((item) => {
        const parts = [item.year, item.month, item.day].filter((part) => part !== undefined && part !== null);
        return `${item.dateTimeGrouping || "date"} ${parts.join("-")}`.trim();
      });
      valueLabel = `${dateItems.join(", ")}${
        Number(filterColumn.dateGroupItemCount || dateItems.length) > dateItems.length ? "..." : ""
      }`;
    }
    if (!valueLabel && Array.isArray(filterColumn.customFilters) && filterColumn.customFilters.length) {
      const joiner = filterColumn.customFiltersAnd ? " AND " : " OR ";
      valueLabel = filterColumn.customFilters
        .slice(0, 3)
        .map((condition) => `${condition.operator || "condition"} ${condition.val ?? ""}`.trim())
        .join(joiner);
      if (Number(filterColumn.customFilterCount || filterColumn.customFilters.length) > 3) {
        valueLabel = `${valueLabel}...`;
      }
    }
    if (!valueLabel && filterColumn.dynamicFilter) {
      valueLabel = `dynamic ${filterColumn.dynamicFilter.type || "condition"}`;
    }
    if (!valueLabel && filterColumn.top10) {
      const topBottom = filterColumn.top10.top === false ? "bottom" : "top";
      const mode = filterColumn.top10.percent ? "%" : "items";
      valueLabel = `${topBottom} ${filterColumn.top10.val ?? ""} ${mode}`.trim();
    }
    if (valueLabel && filterColumn.blank) {
      valueLabel = `${valueLabel}, (blank)`;
    }
    if (!valueLabel && filterColumn.blank) {
      valueLabel = "(blank)";
    }
    if (!valueLabel) {
      valueLabel = "condition";
    }
    summaries.push(`Excel filter ${column}: ${valueLabel}`);
  }
  for (const sortCondition of autoFilter?.sortConditions || []) {
    const direction = sortCondition.descending ? "desc" : "asc";
    summaries.push(`Excel sort ${sortCondition.ref || ""}: ${direction}`.trim());
  }
  return summaries;
}

export function ExcelDiagnosticsSummary({ diagnostics, lang = "en" }) {
  const items = formatExcelDiagnosticsItems(diagnostics, lang);
  if (!items.length) {
    return null;
  }
  return (
    <div className="excel-diagnostics-summary">
      {items.map((item) => (
        <span key={item}>{item}</span>
      ))}
    </div>
  );
}

export function formatExcelAuditEventTime(value) {
  if (!value) {
    return "";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return String(value);
  }
  return date.toLocaleString();
}

export function formatExcelAuditCountMap(value) {
  if (!value || typeof value !== "object") {
    return "";
  }
  return Object.entries(value)
    .filter(([, count]) => Number(count || 0) > 0)
    .map(([key, count]) => `${key}: ${count}`)
    .join(", ");
}

export function formatExcelAuditWindow(summary) {
  const oldest = summary?.oldestCreatedAt ? String(summary.oldestCreatedAt) : "";
  const latest = summary?.latestCreatedAt ? String(summary.latestCreatedAt) : "";
  if (oldest && latest && oldest !== latest) {
    return `Window: ${oldest} -> ${latest}`;
  }
  if (latest) {
    return `Window: ${latest}`;
  }
  if (oldest) {
    return `Window: ${oldest}`;
  }
  return "";
}

function formatLocalizedCountMap(value, lang, labels = {}) {
  if (!value || typeof value !== "object") {
    return "";
  }
  return Object.entries(value)
    .filter(([, count]) => Number(count || 0) > 0)
    .map(([key, count]) => `${lang === "zh" ? labels[key] || key : key}: ${count}`)
    .join(", ");
}

export function ExcelImportAuditSummary({ summary, lang = "en" }) {
  if (!summary) {
    return null;
  }
  const okCount = Number(summary.okCount || 0);
  const failedCount = Number(summary.failedCount || 0);
  const warningEventCount = Number(summary.warningEventCount || 0);
  const warningFreeEventCount = Number(summary.warningFreeEventCount || 0);
  const zh = lang === "zh";
  const actionLabels = {
    preview: "预览",
    preflight: "方案检查",
    approve: "方案审批",
    publish: "方案发布",
    import: "单表导入",
    batch_import: "批量导入",
  };
  const warningLabels = {
    formulas_static_values: "公式静态值",
    multiple_sheets: "多个工作表",
  };
  const actionCounts = formatLocalizedCountMap(summary.actionCounts, lang, actionLabels);
  const workspaceCounts = formatExcelAuditCountMap(summary.workspaceCounts);
  const warningTypes = formatLocalizedCountMap(summary.warningTypeCounts, lang, warningLabels);
  const warningTypeEvents = formatLocalizedCountMap(summary.warningTypeEventCounts, lang, warningLabels);
  const failureReasons = formatExcelAuditCountMap(summary.failureReasonCounts);
  const rawFilterAction = summary.filters?.action || "all";
  const filterAction = zh ? actionLabels[rawFilterAction] || (rawFilterAction === "all" ? "全部" : rawFilterAction) : rawFilterAction;
  const filterWorkspace = summary.filters?.workspaceId || (zh ? "全部" : "all");
  const limit = summary.filters?.limit;
  const timeWindow = formatExcelAuditWindow(summary);
  return (
    <div className="excel-audit-summary">
      <span>{zh ? `成功 ${okCount}` : `${okCount} ok`}</span>
      <span>{zh ? `失败 ${failedCount}` : `${failedCount} failed`}</span>
      {actionCounts ? <span>{zh ? "操作" : "Actions"}: {actionCounts}</span> : null}
      {workspaceCounts ? <span>{zh ? "工作区" : "Workspaces"}: {workspaceCounts}</span> : null}
      <span>{zh ? "操作筛选" : "Filter action"}: {filterAction}</span>
      <span>{zh ? "工作区筛选" : "Filter workspace"}: {filterWorkspace}</span>
      <span>{zh ? `${warningEventCount} 条含提示记录` : `${warningEventCount} warning event${warningEventCount === 1 ? "" : "s"}`}</span>
      <span>{zh ? `${warningFreeEventCount} 条无提示记录` : `${warningFreeEventCount} warning-free event${warningFreeEventCount === 1 ? "" : "s"}`}</span>
      {warningTypes ? <span>{warningTypes}</span> : null}
      {warningTypeEvents ? <span>{zh ? "涉及提示类型" : "Affected warning types"}: {warningTypeEvents}</span> : null}
      {failureReasons ? <span>{failureReasons}</span> : null}
      {limit !== undefined && limit !== null ? <span>{zh ? "显示上限" : "Limit"}: {limit}</span> : null}
      {timeWindow ? <span>{zh ? timeWindow.replace(/^Window:/, "时间范围：") : timeWindow}</span> : null}
    </div>
  );
}

export function ExcelImportAuditList({ events, lang, onCopyEvent }) {
  if (!events.length) {
    return (
      <div className="excel-audit-empty">
        {lang === "zh" ? "暂无 Excel 导入记录" : "No Excel import events yet"}
      </div>
    );
  }
  return (
    <div className="excel-audit-list">
      {events.map((event) => {
        const warningCount = Number(event.warningSummary?.count || 0);
        const warningTypes = formatLocalizedCountMap(event.warningSummary?.types, lang, {
          formulas_static_values: "公式静态值",
          multiple_sheets: "多个工作表",
        });
        const tableText = (event.tableIds || []).slice(0, 3).join(", ");
        return (
          <article className="excel-audit-event" key={event.id}>
            <div className="excel-audit-event-head">
              <div>
                <strong>{event.filename || "workbook.xlsx"}</strong>
                <span>{formatExcelAuditEventTime(event.createdAt)}</span>
              </div>
              <span className={event.ok ? "excel-audit-status ok" : "excel-audit-status failed"}>
                {event.ok ? (lang === "zh" ? "成功" : "ok") : event.reason || (lang === "zh" ? "失败" : "failed")}
              </span>
            </div>
            <div className="excel-audit-event-meta">
              <span>{lang === "zh" ? ({ preview: "预览", preflight: "方案检查", approve: "方案审批", publish: "方案发布", import: "单表导入", batch_import: "批量导入" }[event.action] || event.action || "导入") : event.action || "import"}</span>
              {event.workspaceId ? <span>{event.workspaceId}</span> : null}
              {tableText ? <span>{tableText}</span> : null}
              <span>{lang === "zh" ? `${warningCount} 条提示` : `${warningCount} warning${warningCount === 1 ? "" : "s"}`}</span>
            </div>
            <ExcelDiagnosticsSummary diagnostics={event.diagnostics} lang={lang} />
            {warningTypes ? <div className="excel-audit-warning-types">{warningTypes}</div> : null}
            <div className="excel-audit-event-actions">
              <button className="ghost-button" type="button" onClick={() => onCopyEvent?.(event)}>
                {lang === "zh" ? "复制事件 JSON" : "Copy Event JSON"}
              </button>
            </div>
          </article>
        );
      })}
    </div>
  );
}

export function ExcelAutoFilterControls({ table, columns, filters, onChange, onClear }) {
  const filterColumns = getAutoFilterColumns(table, columns);
  if (!filterColumns.length) {
    return null;
  }
  const hasActiveFilter = Object.values(filters || {}).some((value) => String(value || "").trim());
  const importedSummaries = formatImportedAutoFilterSummaries(table);
  return (
    <div className="excel-filter-bar">
      {importedSummaries.length ? (
        <div className="excel-imported-filter-summary">
          {importedSummaries.map((summary) => (
            <span key={summary}>{summary}</span>
          ))}
        </div>
      ) : null}
      {filterColumns.map((column) => (
        <label className="excel-filter-control" key={column.id || column.key}>
          <span>{column.title || column.key}</span>
          <input
            value={filters?.[column.key] || ""}
            onChange={(event) => onChange(column.key, event.target.value)}
            placeholder="Filter"
          />
        </label>
      ))}
      <button
        className="ghost-button excel-filter-clear"
        type="button"
        disabled={!hasActiveFilter}
        onClick={onClear}
      >
        Clear
      </button>
    </div>
  );
}
