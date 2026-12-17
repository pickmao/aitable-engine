import React, { useRef, useState } from "react";
import { parseExcelExportFilename, triggerExcelBlobDownload } from "../excelExport.js";
import { workbookError } from "./client.js";
import "./workbook.css";

export { useWorkbooks } from "./useWorkbooks.js";

const labels = (lang) => (zh, en) => lang === "zh" ? zh : en;

export function TemplateOption({ draft, update, lang }) {
  const copy = labels(lang);
  return <label className="wb-option">
    <input type="checkbox" checked={draft.workbookMode === "template"}
      onChange={(event) => {
        const workbookMode = event.target.checked ? "template" : undefined;
        update((current) => ({ ...current, workbookMode, importPlan: null, warningsAcknowledged: false }));
      }} />
    <span><strong>{copy("保留工作簿模板", "Keep workbook template")}</strong>
      {copy("一起导入所选工作表，仅回写数据值。刷新页面后需重新选择原文件。", "Import selected sheets together. Only data values can be written back. Select the original again after a reload.")}</span>
  </label>;
}

export function WorkbookNavigation({ books, tableId, lang, onSelect, busy }) {
  if (!books.items.length) return null;
  return <section className="wb-tree">
    <h3>{labels(lang)("工作簿", "Workbooks")}</h3>
    {books.items.map((book) => <details key={book.workbookId} open={books.active === book}>
      <summary>{book.name}</summary>
      {book.sheets.map(({ tableId: id, sheetName }) =>
        <button type="button" key={id} disabled={busy} aria-current={id === tableId ? "page" : undefined}
          onClick={() => onSelect({ tableId: id, name: sheetName })}>{sheetName}</button>)}
    </details>)}
  </section>;
}

function Changes({ report, copy }) {
  return <>
    <p>{report.changedCells} {copy("处已提交修改", "committed changes")}</p>
    {report.reasons?.map((reason, i) => <p role="alert" key={i}>{reason}</p>)}
    {report.sheets.map((sheet) => <details key={sheet.tableId} open={sheet.changedCells > 0}>
      <summary>{sheet.sheetName} · {sheet.changedCells} {copy("处修改", "changes")} · {sheet.formulaCount} {copy("个公式", "formulas")}</summary>
      {sheet.changes?.map(({ cell, before, after }) =>
        <div key={cell}><code>{cell}</code> <del>{String(before ?? "∅")}</del> → <ins>{String(after ?? "∅")}</ins></div>)}
      {sheet.changedCells > sheet.changes?.length && <p>{copy("仅展示部分变更", "Showing a sample of changes")}</p>}
      {sheet.formulaCount > 0 && <FormulaList sheet={sheet} copy={copy} />}
    </details>)}
  </>;
}

function FormulaList({ sheet, copy }) {
  const [query, setQuery] = useState("");
  const formulas = Object.entries(sheet.formulas || {}).filter(([cell]) => cell.startsWith(query.trim().toUpperCase()));
  return <div>
    <input type="search" aria-label={copy("查找公式地址", "Find formula address")} placeholder="A1"
      value={query} onChange={(event) => setQuery(event.target.value)} />
    {formulas.slice(0, 100).map(([cell, formula]) => <div key={cell}><strong>ƒ {cell}</strong> <code>{formula}</code></div>)}
    {formulas.length > 100 && <p>{copy("显示前 100 项，输入地址筛选", "First 100 results. Filter by address.")}</p>}
  </div>;
}

export function WorkbookTabs({ books, tableId, lang, busy, onSelect, canExport, canRename }) {
  const copy = labels(lang);
  const dialog = useRef(null);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  const [source, setSource] = useState(null);
  const { active, report, failure } = books;
  const file = source || books.file;
  const current = active.sheets.find((sheet) => sheet.tableId === tableId);
  const stale = report?.pendingRecalculation || report?.sheets.some((sheet) => sheet.pendingRecalculation);
  async function perform(action) {
    setWorking(true);
    setError("");
    try { await action(); }
    catch (reason) { setError(workbookError(reason, copy("操作失败", "Operation failed"))); }
    finally { setWorking(false); }
  }
  async function download() {
    const result = await books.download(file);
    const name = parseExcelExportFilename(result.contentDisposition, active.name + ".xlsx");
    if (!dialog.current?.open) return;
    triggerExcelBlobDownload(result.blob, name);
    dialog.current.close();
  }
  return <>
    <nav className="wb-tabs" aria-label={copy("工作表", "Worksheets")}>
      <button type="button" className="wb-inspect" onClick={() => { books.refresh(); dialog.current.showModal(); }}>
        {active.name} · {copy("检查与导出", "Review & export")}
      </button>
      {active.sheets.map(({ tableId: id, sheetName }) =>
        <button type="button" key={id} disabled={busy} aria-current={id === tableId ? "page" : undefined}
          onClick={() => onSelect({ tableId: id, name: sheetName })}>{sheetName}</button>)}
    </nav>
    <div className="wb-status" role="status">
      <span>{copy("AI 当前工作表", "AI active sheet")} · {current.sheetName}</span>
      {stale && <strong>{copy("公式结果可能过期，请导出后用 Excel 重算", "Formula values may be stale. Recalculate in Excel after export.")}</strong>}
      {report && !report.compatible && <strong>{copy("模板回写受限", "Template export restricted")}</strong>}
      {failure && <strong>{failure}</strong>}
    </div>
    <dialog className="wb-dialog" ref={dialog} onCancel={(event) => { if (working) event.preventDefault(); }} aria-label={copy("工作簿检查", "Inspect workbook")}>
      <header><h3>{active.name}</h3><button type="button" disabled={working} onClick={() => dialog.current.close()}>{copy("关闭", "Close")}</button></header>
      {canRename && <form onSubmit={(event) => {
        event.preventDefault();
        const name = new FormData(event.currentTarget).get("name").trim();
        if (name) perform(() => books.rename(name));
      }}>
        <input key={active.name} maxLength={120} required name="name" defaultValue={active.name} aria-label={copy("工作簿名称", "Workbook name")} />
        <button disabled={working || busy}>{copy("重命名", "Rename")}</button>
      </form>}
      {report ? <Changes report={report} copy={copy} /> : <p>{failure || copy("正在检查…", "Checking…")}</p>}
      {stale && <p>{copy("网页显示导入时的公式值，请在 Excel 中重算。", "Formula values are snapshots. Recalculate in Excel.")}</p>}
      <p>{copy("导出数据副本仅包含当前表，公式保存为值。模板导出保留原文件中的其余内容。", "A values copy contains only this sheet. Template export retains the rest of the original file.")}</p>
      {canExport && <footer>
        <label>{copy("选择导入时的原文件", "Choose the original file")}
          <input type="file" accept=".xlsx" disabled={working} onChange={(event) => setSource(event.target.files?.[0])} />
        </label>
        {file && <small>{file.name}</small>}
        <button type="button" disabled={busy || working || !file || !report?.compatible}
          onClick={() => perform(download)}>{copy("按原模板导出", "Export with original template")}</button>
      </footer>}
      {error && <p role="alert">{error}</p>}
    </dialog>
  </>;
}
