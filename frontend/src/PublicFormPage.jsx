import { useEffect, useMemo, useState } from "react";

import { getPublicCollectionFormV2, submitPublicCollectionFormV2 } from "./api.js";


function newIdempotencyKey() {
  return globalThis.crypto?.randomUUID?.() || `form-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function tokenFromPath() {
  const match = window.location.pathname.match(/^\/f\/([^/]+)\/?$/);
  try {
    return match ? decodeURIComponent(match[1]) : "";
  } catch {
    return "";
  }
}

function errorMessage(payload) {
  return payload?.data?.error?.message || payload?.message || "提交失败，请稍后重试。";
}

export default function PublicFormPage() {
  const token = useMemo(tokenFromPath, []);
  const [form, setForm] = useState(null);
  const [values, setValues] = useState({});
  const [idempotencyKey, setIdempotencyKey] = useState(newIdempotencyKey);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(null);

  useEffect(() => {
    document.documentElement.lang = "zh-CN";
    document.title = "填写表单｜AITable";
    let robots = document.querySelector('meta[name="robots"]');
    if (!robots) {
      robots = document.createElement("meta");
      robots.name = "robots";
      document.head.appendChild(robots);
    }
    robots.content = "noindex,nofollow,noarchive";
  }, []);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      try {
        const response = await getPublicCollectionFormV2(token);
        if (!active) return;
        if (response.code !== 0) throw new Error(errorMessage(response));
        setForm(response.data);
        document.title = `${response.data.title}｜AITable`;
      } catch (loadError) {
        if (active) setError(loadError.message);
      } finally {
        if (active) setLoading(false);
      }
    }
    if (token) load();
    else {
      setError("表单链接无效。");
      setLoading(false);
    }
    return () => { active = false; };
  }, [token]);

  function setValue(fieldId, value) {
    setValues((current) => ({ ...current, [fieldId]: value }));
  }

  async function submit(event) {
    event.preventDefault();
    if (!form || submitting) return;
    setSubmitting(true);
    setError("");
    try {
      const response = await submitPublicCollectionFormV2(token, { idempotencyKey, values });
      if (response.code !== 0) throw new Error(errorMessage(response));
      setSuccess(response.data);
    } catch (submitError) {
      setError(submitError.message);
    } finally {
      setSubmitting(false);
    }
  }

  function restart() {
    setValues({});
    setIdempotencyKey(newIdempotencyKey());
    setSuccess(null);
    setError("");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  if (loading) {
    return <main className="public-form-page"><section className="public-form-card public-form-state"><div className="public-form-spinner" /><p>正在加载表单…</p></section></main>;
  }
  if (!form) {
    return <main className="public-form-page"><section className="public-form-card public-form-state"><div className="public-form-state-icon">×</div><h1>无法打开表单</h1><p>{error || "表单不存在、已关闭或链接已经失效。"}</p></section></main>;
  }
  if (success) {
    return <main className="public-form-page"><section className="public-form-card public-form-success"><div className="public-form-state-icon success">✓</div><span className="public-form-brand">AITable 表单</span><h1>{success.successMessage || form.successMessage}</h1><p>提交时间：{success.submittedAt ? new Date(success.submittedAt).toLocaleString("zh-CN") : "刚刚"}</p><button type="button" onClick={restart}>再填一份</button><small>请勿重复点击返回键提交；“再填一份”会创建一份新的填写。</small></section></main>;
  }

  return (
    <main className="public-form-page">
      <section className="public-form-card">
        <header className="public-form-header">
          <span className="public-form-brand">AITable 表单</span>
          <h1>{form.title}</h1>
          {form.description ? <p>{form.description}</p> : null}
          <div className="public-form-meta"><span>v{form.version}</span><span>{form.identityMode === "anonymous" ? "匿名填写" : "姓名 / 工号为声明信息"}</span>{form.repeatPolicy === "employee_id_once" ? <span>每个工号限填一次</span> : null}</div>
        </header>
        <form className="public-form-fields" onSubmit={submit}>
          {form.fields.map((field, index) => (
            <label className={`public-form-field type-${field.controlType}`} key={field.fieldId}>
              <span className="public-form-label"><b>{index + 1}.</b> {field.label}{field.required ? <em>*</em> : null}</span>
              {field.description ? <small>{field.description}</small> : null}
              {field.controlType === "text" ? <input type="text" value={values[field.fieldId] || ""} required={field.required} maxLength={5000} onChange={(event) => setValue(field.fieldId, event.target.value)} /> : null}
              {field.controlType === "number" ? <input type="number" value={values[field.fieldId] ?? ""} required={field.required} step="any" inputMode="decimal" onChange={(event) => setValue(field.fieldId, event.target.value)} /> : null}
              {field.controlType === "date" ? <input type="date" value={values[field.fieldId] || ""} required={field.required} onChange={(event) => setValue(field.fieldId, event.target.value)} /> : null}
              {field.controlType === "select" ? <select value={values[field.fieldId] || ""} required={field.required} onChange={(event) => setValue(field.fieldId, event.target.value)}><option value="">请选择</option>{(field.options || []).map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select> : null}
              {field.controlType === "boolean" ? <span className="public-form-boolean"><input type="checkbox" checked={Boolean(values[field.fieldId])} onChange={(event) => setValue(field.fieldId, event.target.checked)} />确认 / 是</span> : null}
            </label>
          ))}
          {error ? <div className="public-form-error" role="alert">{error}<small>网络不稳定时可直接重试；系统会沿用本次填写编号，不会重复新增。</small></div> : null}
          <button className="public-form-submit" type="submit" disabled={submitting}>{submitting ? "正在提交…" : "提交"}</button>
          <p className="public-form-privacy">声明的姓名和工号仅按填写内容记录，不代表系统已验证身份。</p>
        </form>
      </section>
    </main>
  );
}
