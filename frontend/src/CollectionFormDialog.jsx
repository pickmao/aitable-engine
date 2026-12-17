import { useEffect, useMemo, useState } from "react";
import QRCode from "qrcode";

import {
  closeCollectionFormV2,
  createCollectionFormDraftV2,
  listCollectionFormsV2,
  publishCollectionFormV2,
  updateCollectionFormDraftV2,
} from "./api.js";


function envelopeData(result) {
  if (result?.code === 0) return result.data;
  throw new Error(result?.data?.error?.message || result?.message || "操作失败");
}

function orderedColumns(table) {
  const columns = Array.isArray(table?.columns) ? table.columns : [];
  const byId = new Map(columns.map((column) => [column.id, column]));
  const result = (table?.columnOrder || []).map((id) => byId.get(id)).filter(Boolean);
  columns.forEach((column) => {
    if (!result.includes(column)) result.push(column);
  });
  return result;
}

function initialDraft(table, lang) {
  const fields = orderedColumns(table)
    .filter((column) => column.type !== "formula" && !column.format?.hidden)
    .map((column) => ({ columnId: column.id, label: column.title || column.key, description: "", required: Boolean(column.required) }));
  return {
    formId: "",
    title: lang === "zh" ? `${table?.meta?.name || "当前表格"}填报` : `${table?.meta?.name || "Current table"} form`,
    description: "",
    successMessage: lang === "zh" ? "提交成功，感谢填写。" : "Submitted successfully. Thank you.",
    identityMode: "anonymous",
    repeatPolicy: "allow",
    identity: {},
    fields,
    status: "draft",
    publication: null,
  };
}

function editableForm(form) {
  return {
    ...form,
    identity: { ...(form.identity || {}) },
    fields: (form.fields || []).map((field) => ({ ...field })),
  };
}

function publicLink(token) {
  if (!token) return "";
  return `${window.location.origin}/f/${encodeURIComponent(token)}`;
}

async function copyText(value) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(value);
    return;
  }
  const textarea = document.createElement("textarea");
  textarea.value = value;
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  document.execCommand("copy");
  textarea.remove();
}

export default function CollectionFormDialog({ open, tableId, table, role, lang = "zh", onClose }) {
  const zh = lang === "zh";
  const columns = useMemo(() => orderedColumns(table).filter((column) => column.type !== "formula"), [table]);
  const [forms, setForms] = useState([]);
  const [draft, setDraft] = useState(() => initialDraft(table, lang));
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState("");
  const [qrDataUrl, setQrDataUrl] = useState("");
  const isOwner = role === "owner";
  const link = publicLink(draft?.publication?.token);

  async function reload(selectId) {
    setLoading(true);
    setStatus(zh ? "正在加载表单…" : "Loading forms…");
    try {
      const data = envelopeData(await listCollectionFormsV2(tableId));
      const nextForms = data.forms || [];
      setForms(nextForms);
      const selected = nextForms.find((item) => item.formId === selectId) || nextForms[0];
      setDraft(selected ? editableForm(selected) : initialDraft(table, lang));
      setStatus("");
    } catch (error) {
      setStatus(error.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (open && tableId) reload();
  }, [open, tableId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let active = true;
    if (!link) {
      setQrDataUrl("");
      return undefined;
    }
    QRCode.toDataURL(link, { width: 220, margin: 1, errorCorrectionLevel: "M" })
      .then((value) => active && setQrDataUrl(value))
      .catch(() => active && setQrDataUrl(""));
    return () => { active = false; };
  }, [link]);

  if (!open) return null;

  const selectedIds = new Set((draft.fields || []).map((field) => field.columnId));
  const selectedTextColumns = columns.filter((column) => column.type === "text" && selectedIds.has(column.id));

  function chooseForm(form) {
    setDraft(editableForm(form));
    setStatus("");
  }

  function newForm() {
    setDraft(initialDraft(table, lang));
    setStatus(zh ? "正在创建新表单草稿" : "Creating a new form draft");
  }

  function toggleField(column, checked) {
    setDraft((current) => {
      const fields = checked
        ? [...current.fields, { columnId: column.id, label: column.title || column.key, description: "", required: Boolean(column.required) }]
        : current.fields.filter((field) => field.columnId !== column.id);
      const identity = { ...(current.identity || {}) };
      if (!checked && identity.nameColumnId === column.id) delete identity.nameColumnId;
      if (!checked && identity.employeeIdColumnId === column.id) delete identity.employeeIdColumnId;
      const repeatPolicy = identity.employeeIdColumnId ? current.repeatPolicy : "allow";
      return { ...current, fields, identity, repeatPolicy };
    });
  }

  function updateField(columnId, patch) {
    setDraft((current) => ({
      ...current,
      fields: current.fields.map((field) => field.columnId === columnId ? { ...field, ...patch } : field),
    }));
  }

  function payload() {
    return {
      title: draft.title,
      description: draft.description,
      successMessage: draft.successMessage,
      identityMode: draft.identityMode,
      repeatPolicy: draft.repeatPolicy,
      identity: draft.identity || {},
      fields: draft.fields.map(({ columnId, label, description, required }) => ({ columnId, label, description, required })),
    };
  }

  async function save() {
    setSaving(true);
    setStatus(zh ? "正在保存草稿…" : "Saving draft…");
    try {
      const result = draft.formId
        ? await updateCollectionFormDraftV2(draft.formId, payload())
        : await createCollectionFormDraftV2({ tableId, ...payload() });
      const saved = envelopeData(result);
      await reload(saved.formId);
      setStatus(zh ? "草稿已保存" : "Draft saved");
      return saved;
    } catch (error) {
      setStatus(error.message);
      return null;
    } finally {
      setSaving(false);
    }
  }

  async function publish() {
    if (!isOwner) return;
    if (draft.publication?.status === "active" && !window.confirm(zh ? "重新发布会让旧链接立即失效，继续吗？" : "Republishing immediately invalidates the old link. Continue?")) return;
    setSaving(true);
    setStatus(zh ? "正在保存并发布…" : "Saving and publishing…");
    try {
      let target = await save();
      if (!target) return;
      target = envelopeData(await publishCollectionFormV2(target.formId));
      await reload(target.formId);
      setStatus(zh ? "已发布，可复制链接发到微信" : "Published. The link is ready to share.");
    } catch (error) {
      setStatus(error.message);
    } finally {
      setSaving(false);
    }
  }

  async function closeForm() {
    if (!isOwner || !draft.formId || !window.confirm(zh ? "关闭后该公开链接将立即停止接收提交。" : "The public link will stop accepting submissions immediately.")) return;
    setSaving(true);
    try {
      const closed = envelopeData(await closeCollectionFormV2(draft.formId));
      await reload(closed.formId);
      setStatus(zh ? "表单已关闭" : "Form closed");
    } catch (error) {
      setStatus(error.message);
    } finally {
      setSaving(false);
    }
  }

  const wechatCopy = zh
    ? `请填写「${draft.title}」\n${link}\n填写完成后请直接提交，谢谢。`
    : `Please complete “${draft.title}”\n${link}`;

  return (
    <div className="dialog-backdrop collection-form-backdrop" role="presentation" onMouseDown={onClose}>
      <section className="card collection-form-dialog" role="dialog" aria-modal="true" aria-labelledby="collection-form-title" tabIndex={-1} onMouseDown={(event) => event.stopPropagation()}>
        <header className="collection-form-heading">
          <div>
            <span className="eyebrow">{zh ? "表单下发" : "Form distribution"}</span>
            <h2 id="collection-form-title">{zh ? "发布填报" : "Publish form"}</h2>
            <p>{zh ? "每个表单有独立链接；重新发布只替换当前表单的链接。" : "Each form has an independent link. Republishing rotates only that form's link."}</p>
          </div>
          <button className="ghost-button" data-dialog-initial-focus onClick={onClose}>{zh ? "关闭" : "Close"}</button>
        </header>

        <div className="collection-form-layout">
          <aside className="collection-form-list">
            <button className="collection-form-new" disabled={loading || saving} onClick={newForm}>＋ {zh ? "新建表单" : "New form"}</button>
            {forms.map((form) => (
              <button key={form.formId} className={form.formId === draft.formId ? "active" : ""} onClick={() => chooseForm(form)}>
                <strong>{form.title}</strong>
                <span>{form.status} · {form.submissionCount || 0} {zh ? "份" : "submissions"}</span>
              </button>
            ))}
            {!forms.length && !loading ? <p>{zh ? "还没有表单。" : "No forms yet."}</p> : null}
          </aside>

          <div className="collection-form-editor">
            <div className="collection-form-section form-basics">
              <label><span>{zh ? "标题" : "Title"}</span><input value={draft.title || ""} maxLength={160} onChange={(event) => setDraft({ ...draft, title: event.target.value })} /></label>
              <label><span>{zh ? "说明" : "Description"}</span><textarea value={draft.description || ""} maxLength={4000} rows={3} onChange={(event) => setDraft({ ...draft, description: event.target.value })} /></label>
              <label><span>{zh ? "提交成功文案" : "Success message"}</span><input value={draft.successMessage || ""} maxLength={1000} onChange={(event) => setDraft({ ...draft, successMessage: event.target.value })} /></label>
            </div>

            <div className="collection-form-section">
              <div className="collection-section-title"><strong>{zh ? "填报字段" : "Fields"}</strong><span>{draft.fields.length}/{columns.length}</span></div>
              <div className="collection-field-list">
                {columns.map((column) => {
                  const selected = draft.fields.find((field) => field.columnId === column.id);
                  return (
                    <div className={`collection-field-row ${selected ? "selected" : ""}`} key={column.id}>
                      <label className="collection-field-check"><input type="checkbox" checked={Boolean(selected)} onChange={(event) => toggleField(column, event.target.checked)} /><span>{column.title || column.key}</span><small>{column.type}{column.format?.hidden ? ` · ${zh ? "隐藏列" : "hidden"}` : ""}</small></label>
                      {selected ? <><input aria-label={`${column.title} label`} value={selected.label || ""} onChange={(event) => updateField(column.id, { label: event.target.value })} /><label className="collection-required"><input type="checkbox" checked={Boolean(selected.required)} onChange={(event) => updateField(column.id, { required: event.target.checked })} />{zh ? "必填" : "Required"}</label></> : null}
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="collection-form-section collection-identity-grid">
              <label><span>{zh ? "填写身份" : "Identity"}</span><select value={draft.identityMode} onChange={(event) => setDraft({ ...draft, identityMode: event.target.value, identity: event.target.value === "anonymous" ? {} : draft.identity, repeatPolicy: event.target.value === "anonymous" ? "allow" : draft.repeatPolicy })}><option value="anonymous">{zh ? "匿名填写" : "Anonymous"}</option><option value="declared_identity">{zh ? "声明姓名 / 工号" : "Declared name / ID"}</option></select></label>
              {draft.identityMode === "declared_identity" ? <>
                <label><span>{zh ? "姓名列" : "Name column"}</span><select value={draft.identity?.nameColumnId || ""} onChange={(event) => setDraft({ ...draft, identity: { ...draft.identity, nameColumnId: event.target.value || undefined } })}><option value="">{zh ? "不收集" : "Not collected"}</option>{selectedTextColumns.map((column) => <option key={column.id} value={column.id}>{column.title || column.key}</option>)}</select></label>
                <label><span>{zh ? "工号列" : "Employee ID column"}</span><select value={draft.identity?.employeeIdColumnId || ""} onChange={(event) => setDraft({ ...draft, identity: { ...draft.identity, employeeIdColumnId: event.target.value || undefined }, repeatPolicy: event.target.value ? draft.repeatPolicy : "allow" })}><option value="">{zh ? "不收集" : "Not collected"}</option>{selectedTextColumns.map((column) => <option key={column.id} value={column.id}>{column.title || column.key}</option>)}</select></label>
                <label><span>{zh ? "重复提交" : "Repeat policy"}</span><select value={draft.repeatPolicy} onChange={(event) => setDraft({ ...draft, repeatPolicy: event.target.value })}><option value="allow">{zh ? "允许多次提交" : "Allow repeats"}</option><option value="employee_id_once" disabled={!draft.identity?.employeeIdColumnId}>{zh ? "每个工号一次" : "One per employee ID"}</option></select></label>
              </> : null}
            </div>

            {link ? <div className="collection-form-section collection-share-panel">
              <div><strong>{zh ? "微信分享已就绪" : "Ready to share"}</strong><span>v{draft.publication.version} · {draft.submissionCount || 0} {zh ? "份提交" : "submissions"}</span><input readOnly value={link} /><div className="collection-share-actions"><button onClick={() => copyText(link).then(() => setStatus(zh ? "链接已复制" : "Link copied"))}>{zh ? "复制链接" : "Copy link"}</button><button className="ghost-button" onClick={() => copyText(wechatCopy).then(() => setStatus(zh ? "微信文案已复制" : "Share message copied"))}>{zh ? "复制微信文案" : "Copy message"}</button></div></div>
              {qrDataUrl ? <img src={qrDataUrl} alt={zh ? "表单二维码" : "Form QR code"} /> : null}
            </div> : null}

            <footer className="collection-form-footer">
              <span className={status ? "collection-form-status" : ""}>{status || (isOwner ? (zh ? "所有者可发布和关闭" : "Owners can publish and close") : (zh ? "编辑者只能保存草稿" : "Editors can save drafts only"))}</span>
              <div><button className="ghost-button" disabled={saving || !draft.fields.length || !draft.title.trim()} onClick={save}>{saving ? (zh ? "处理中…" : "Working…") : (zh ? "保存草稿" : "Save draft")}</button>{draft.publication?.status === "active" && isOwner ? <button className="danger-button" disabled={saving} onClick={closeForm}>{zh ? "关闭" : "Close"}</button> : null}<button disabled={!isOwner || saving || !draft.fields.length || !draft.title.trim()} title={!isOwner ? (zh ? "只有所有者可以发布" : "Only owners can publish") : ""} onClick={publish}>{draft.publication?.status === "active" ? (zh ? "重新发布" : "Republish") : (zh ? "确认并发布" : "Review and publish")}</button></div>
            </footer>
          </div>
        </div>
      </section>
    </div>
  );
}
