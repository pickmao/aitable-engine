import { useEffect, useState } from "react";

function userInitial(user) {
  const label = String(user?.displayName || user?.email || "AITable").trim();
  return label ? label.slice(0, 1).toUpperCase() : "A";
}

export default function AccountDialog({ lang, user, onClose, onSave }) {
  const copy = (zh, en) => (lang === "zh" ? zh : en);
  const [displayName, setDisplayName] = useState(user?.displayName || "");
  const [status, setStatus] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setDisplayName(user?.displayName || "");
    setStatus("");
  }, [user]);

  async function handleSubmit(event) {
    event.preventDefault();
    const nextName = displayName.trim();
    if (!nextName) {
      setStatus(copy("请输入姓名或称呼。", "Enter a name."));
      return;
    }
    setSaving(true);
    setStatus("");
    try {
      await onSave(nextName);
      onClose();
    } catch (error) {
      setStatus(error instanceof Error ? error.message : String(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="dialog-backdrop" onClick={onClose}>
      <section
        className="card account-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="account-dialog-title"
        tabIndex={-1}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="panel-heading account-dialog-heading">
          <div>
            <p className="eyebrow">{copy("账户", "Account")}</p>
            <h2 id="account-dialog-title">{copy("个人资料", "Your profile")}</h2>
            <span>{copy("修改你在工作区内显示的名称。", "Update the name shown across your workspaces.")}</span>
          </div>
          <button className="ghost-button dialog-close-button" type="button" onClick={onClose}>
            {copy("关闭", "Close")}
          </button>
        </div>

        <form className="account-profile-form" onSubmit={handleSubmit}>
          <div className="account-avatar" aria-hidden="true">{userInitial(user)}</div>
          <label>
            <span>{copy("显示名称", "Display name")}</span>
            <input
              autoFocus
              data-dialog-initial-focus
              value={displayName}
              maxLength={80}
              onChange={(event) => setDisplayName(event.target.value)}
            />
          </label>
          <label>
            <span>{copy("登录邮箱", "Sign-in email")}</span>
            <input value={user?.email || ""} readOnly aria-readonly="true" />
            <small>{copy("邮箱暂不支持在此修改。", "Email changes are not available here yet.")}</small>
          </label>
          {status ? <p className="account-profile-status" role="alert">{status}</p> : null}
          <div className="account-dialog-actions">
            <button className="ghost-button" type="button" disabled={saving} onClick={onClose}>
              {copy("取消", "Cancel")}
            </button>
            <button type="submit" disabled={saving}>
              {saving ? copy("正在保存…", "Saving…") : copy("保存资料", "Save profile")}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
