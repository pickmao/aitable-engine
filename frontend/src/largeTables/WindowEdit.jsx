import React, { useEffect, useRef, useState } from "react";
import { prepareWindowEdit, commitWindowEdit } from "./windowEdit.js";

export default function WindowEdit({ id, t, draft, onDone, onCancel, onFailure, setBusy }) {
  const [preview, setPreview] = useState(null);
  const [working, setWorking] = useState(false);
  const alive = useRef(true);
  const { type, value, undo, title, ...address } = draft;
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; preview?.release(); };
  }, [preview]);

  async function submit(event) {
    event.preventDefault();
    if (working) return;
    const field = event.currentTarget.elements.cell;
    const nextValue = undo ? value : !field ? undefined : type === "number" ? field.valueAsNumber
      : type === "boolean" ? field.value === "true" : field.value;
    setWorking(true);
    setBusy(true);
    try {
      if (preview) {
        const version = await commitWindowEdit(id, preview);
        if (alive.current) onDone(undo ? null : { ...draft, value: preview.before, baseVersion: version, undo: true });
      } else {
        const result = await prepareWindowEdit(id, { ...address, value: nextValue, requestId: crypto.randomUUID() });
        if (alive.current) setPreview(result);
        else result.release();
      }
    } catch (failure) {
      if (alive.current) onFailure(failure.message);
    } finally {
      if (alive.current) { setWorking(false); setBusy(false); }
    }
  }

  return <form className="reader-edit" onSubmit={submit}>
    <strong>{undo && t("撤销 · ", "Undo · ")}{title} · {address.rowIndex + 1}</strong>
    {preview ? <span role="status"><del>{JSON.stringify(preview.before)}</del> → <ins>{JSON.stringify(preview.after)}</ins></span>
      : undo ? <span>{JSON.stringify(value)}</span>
      : type === "boolean" ? <select autoFocus aria-label={title} name="cell" defaultValue={String(value ?? "")} required>
        <option disabled value="">—</option><option value="true">TRUE</option><option value="false">FALSE</option>
      </select> : <input autoFocus aria-label={title} name="cell" defaultValue={value ?? ""} disabled={working}
        type={type === "number" ? "number" : "text"} required={type === "number"} step="any" />}
    <button disabled={working} data-testid="reader-submit">{preview ? t("确认修改", "Confirm edit") : t("预览修改", "Preview edit")}</button>
    <button type="button" disabled={working} onClick={onCancel}>{t("取消", "Cancel")}</button>
  </form>;
}
