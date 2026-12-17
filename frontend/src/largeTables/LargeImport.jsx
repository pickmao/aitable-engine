import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { request, requestFormData } from "../api.js";

const endpoint = "/api/v2/large-imports";
function errorText(result) {
  return result.detail?.message || result.message || String(result.detail || "Import unavailable");
}

export default function LargeImport({ workspaceId, lang, disabled, onOpen }) {
  const t = (zh, en) => lang === "zh" ? zh : en;
  const dialog = useRef(null);
  const [enabled, setEnabled] = useState(false);
  const [jobId, setJobId] = useState("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [working, setWorking] = useState(false);
  const [finished, setFinished] = useState(null);
  const open = useRef(onOpen);
  open.current = onOpen;
  useEffect(() => {
    if (!workspaceId || import.meta.env.VITE_LARGE_TABLE_READER === "0") return;
    let valid = true;
    request(endpoint + "/capabilities?" + new URLSearchParams({ workspaceId })).then((result) => {
      if (valid) setEnabled(result.enabled === true);
    }).catch(() => {});
    return () => { valid = false; };
  }, [workspaceId]);

  useEffect(() => {
    if (!jobId) return;
    let valid = true;
    let timer;
    async function poll() {
      try {
        const result = await request(endpoint + "/" + encodeURIComponent(jobId));
        if (!valid) return;
        if (result.status === "completed" && result.tableId) {
          setJobId("");
          setStatus("");
          const item = { tableId: result.tableId, name: result.name, rowCount: result.rows, workspaceId };
          if (dialog.current?.open) {
            dialog.current.close();
            open.current(item);
          } else setFinished(item);
          return;
        }
        if (result.status === "failed") {
          setJobId("");
          setStatus("");
          setError(errorText(result));
          return;
        }
        if (!["queued", "running"].includes(result.status)) throw new Error(errorText(result));
        setStatus(result.status === "queued" ? t("排队中", "Queued") : t("正在导入", "Importing") + " · " + (result.rows || 0));
        timer = setTimeout(poll, 1250);
      } catch (failure) {
        if (valid) setError(failure.message);
      }
    }
    poll();
    return () => { valid = false; clearTimeout(timer); };
  }, [jobId, workspaceId, retry, lang]);

  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const file = form.get("file");
    if (!file.name.toLowerCase().endsWith(".xlsx") || file.size > 32 * 1024 * 1024) {
      setError(t("请选择不超过 32 MB 的 .xlsx 文件", "Choose an .xlsx file up to 32 MB"));
      return;
    }
    form.append("workspaceId", workspaceId);
    setWorking(true);
    setError("");
    try {
      const result = await requestFormData(endpoint, form);
      if (!result.jobId) throw new Error(errorText(result));
      setJobId(result.jobId);
      setStatus(t("排队中", "Queued"));
      dialog.current?.querySelector("form")?.reset();
    } catch (failure) { setError(failure.message); }
    finally { setWorking(false); }
  }

  if (!enabled) return null;
  return <>
    <button className="ghost-button" type="button" disabled={disabled} data-testid="large-import-open"
      onClick={() => {
        if (finished) { open.current(finished); setFinished(null); }
        else dialog.current.showModal();
      }}>{finished ? t("打开已导入的大表", "Open imported table") : t("后台导入大表", "Import large table")}{status && " · " + status}</button>
    {createPortal(<dialog ref={dialog} className="large-reader large-import" aria-labelledby="large-import-title"
      onKeyDown={(event) => event.stopPropagation()}>
      <header><strong id="large-import-title">{t("后台导入大表", "Import large table")}</strong>
        <button type="button" onClick={() => dialog.current.close()}>{t("关闭", "Close")}</button></header>
      <p>{t("仅导入数据。请使用单工作表 .xlsx 文件，首行为表头，不含公式。", "Data only. Use an .xlsx file with one sheet, headers in the first row and no formulas.")}</p>
      <p>{t("上限为 32 MB、10 万行、300 列、100 万个非空单元格。", "Up to 32 MB, 100,000 rows, 300 columns and 1,000,000 populated cells.")}</p>
      {jobId ? <p role="status">{status}</p> : <form onSubmit={submit}>
        <input type="file" name="file" accept=".xlsx" required disabled={working} />
        <button disabled={working}>{t("开始导入", "Start import")}</button>
      </form>}
      {error && <p role="alert">{error}</p>}
      {error && jobId && <button onClick={() => { setError(""); setRetry((n) => n + 1); }}>{t("重新查询", "Retry status")}</button>}
    </dialog>, document.body)}
  </>;
}
