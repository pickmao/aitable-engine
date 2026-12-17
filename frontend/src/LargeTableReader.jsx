import React, { useEffect, useRef, useState } from "react";
import { getPreviewSummaryV2, getPreviewWindowV2 } from "./api.js";
import { readEnvelope, isEnvelopeSuccess } from "./appRuntime.js";
import WindowEdit from "./largeTables/WindowEdit.jsx";
import { canEditCell } from "./largeTables/windowEdit.js";
import "./largeTableReader.css";

export const needsReader = (item) => import.meta.env.VITE_LARGE_TABLE_READER !== "0" && item?.rowCount > 5000;

function preview(json) {
  const envelope = readEnvelope(json);
  if (!isEnvelopeSuccess(envelope) || !envelope.data?.preview) throw new Error(envelope.message || "Preview unavailable");
  return envelope.data.preview;
}

export default function LargeTableReader({ item, lang, onClose, onFull }) {
  const t = (cn, en) => lang === "zh" ? cn : en;
  const dialog = useRef(null);
  const [cursor, setCursor] = useState({ row: 0, col: 0 });
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState(null);
  const [undo, setUndo] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const { row, col } = cursor;
  function reload(nextUndo, message) {
    setDraft(null);
    setUndo(nextUndo);
    setNotice(message);
    setCursor({ row, col });
  }
  const { summary, page } = data || {};
  useEffect(() => {
    const node = dialog.current;
    node.showModal();
    return () => node.close();
  }, []);
  useEffect(() => {
    let valid = true;
    setData(null);
    setError("");
    Promise.all([
      getPreviewSummaryV2(item.tableId),
      getPreviewWindowV2(item.tableId, { includeRaw: true, startRow: row, endRow: row + 49, startCol: col, endCol: col + 11 }),
    ]).then(([a, b]) => {
      if (!valid) return;
      const summary = preview(a), page = preview(b);
      if (summary.version !== page.version || summary.tableId !== item.tableId || page.tableId !== item.tableId) {
        throw new Error(t("数据已变化，请刷新。", "Table changed. Refresh to retry."));
      }
      if (row >= summary.rowCount && row || col >= summary.columnCount && col) {
        setCursor({ row: 0, col: 0 });
        return;
      }
      const canEdit = summary.windowEditsEnabled !== false && summary.canEdit === true;
      setUndo((last) => last?.baseVersion === summary.version && canEdit ? last : null);
      setData({ summary: { ...summary, canEdit }, page });
    }).catch((reason) => { if (valid) setError(reason.message); });
    return () => { valid = false; };
  }, [cursor, item.tableId]);
  return <dialog className="large-reader" ref={dialog} onCancel={(event) => { if (busy || draft) { event.preventDefault(); if (!busy) setDraft(null); } else onClose(); }}
    onKeyDown={(event) => event.stopPropagation()} aria-labelledby="large-title" data-testid="large-reader">
    <header><strong id="large-title">{item.name || item.tableId}</strong>
      <span>{summary?.canEdit ? t("点击单元格修改", "Click a cell to edit") : t("分页只读", "Read only")}</span>
      {summary && <span>{summary.rowCount.toLocaleString()} × {summary.columnCount} · v{summary.version}</span>}
      {undo && <button type="button" disabled={!!draft || !page} onClick={() => setDraft(undo)}>{t("撤销上次修改", "Undo last edit")}</button>}
      <button type="button" disabled={!!draft} onClick={() => reload(undo, "")}>{t("刷新", "Refresh")}</button>
      <button type="button" disabled={busy} onClick={onClose}>{t("关闭", "Close")}</button>
    </header>
    {notice && !draft && <p role="status">{notice}</p>}
    {draft && <WindowEdit id={item.tableId} draft={draft} t={t} setBusy={setBusy}
      onDone={(last) => reload(last, t("修改已保存", "Edit saved"))}
      onFailure={(message) => reload(null, message + t("。已请求最新数据，请核对后重试。", ". Reloading. Verify before retrying."))}
      onCancel={() => setDraft(null)} />}
    {error ? <p role="alert">{error}</p> : !page ? <p role="status">{t("加载中…", "Loading…")}</p> : <>
      <div className="large-reader-scroll"><table>
        <thead><tr><th>#</th>{page.columns.map(c => <th key={c.columnId}>{c.title}</th>)}</tr></thead>
        <tbody>{page.rows.map(r => <tr key={r.rowId}><th>{r.index + 1}</th>
          {r.cells.map((c, index) => {
            const column = page.columns[index];
            return <td key={c.columnId} title={c.display}>
              {canEditCell(summary, column, c) ? <button type="button" className="reader-value"
                aria-label={column.title + " · " + (r.index + 1) + " · " + c.display}
                disabled={!!draft} onClick={() => setDraft({
                  rowId: r.rowId, rowIndex: r.index, columnKey: c.columnKey, baseVersion: summary.version,
                  title: column.title, type: column.type, value: c.raw,
                })}>{c.display || "—"}</button> : c.display}
            </td>;
          })}</tr>)}</tbody>
      </table></div>
      <fieldset disabled={!!draft}><footer>
        <button disabled={!row} onClick={() => setCursor({ row: Math.max(0, row-50), col })}>{t("上一页","Prev")}</button>
        <strong>{page.range}</strong>
        <button data-testid="reader-next" disabled={row + 50 >= summary.rowCount} onClick={() => setCursor({ row: row+50, col })}>{t("下一页","Next")}</button>
        <form onSubmit={e => {
          e.preventDefault();
          const offset = Number(e.currentTarget.elements.line.value) - 1;
          setCursor({ row: Math.floor(offset / 50) * 50, col });
        }}>
          <input type="number" aria-label={t("行号","Row")} name="line" min="1" max={summary.rowCount} required />
          <button>{t("跳转到行","Go to row")}</button>
        </form>
        <button disabled={!col} onClick={() => setCursor({ row, col: Math.max(0, col-12) })}>{t("向左","Left")}</button>
        <button disabled={col+12 >= summary.columnCount} onClick={() => setCursor({ row, col: col+12 })}>{t("向右","Right")}</button>
      </footer></fieldset>
    </>}
    <footer><small>{t("打开编辑器需要加载整表，可能较慢。", "The editor loads the entire table and may be slow.")}</small>
      <button disabled={!!draft} onClick={onFull}>{t("加载整表", "Load full table")}</button>
    </footer>
  </dialog>;
}
