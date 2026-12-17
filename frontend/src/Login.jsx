import React, { useState } from "react";
import { AUTH_TOKEN_STORAGE_KEY, clearLocalSessionSignedOut } from "./authGate.js";
import "./login.css";

const params = new URLSearchParams(location.search);
const guestToken = new URLSearchParams(location.hash.slice(1)).get("guestToken") || "";
if (guestToken) history.replaceState(null, "", location.pathname + location.search);

function returnUrl() {
  const home = new URL("/", location.origin);
  try {
    const url = new URL(params.get("next") || "/", home);
    if (url.origin === home.origin && ["/", "/embed", "/embed/"].includes(url.pathname)) {
      url.searchParams.delete("token");
      url.hash = "";
      return url;
    }
  } catch { /* Invalid return URL: use the workspace root. */ }
  return home;
}

async function post(path, body = {}) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok || result.code !== 0) {
    throw new Error(typeof result.detail === "string" ? result.detail : result.message || response.statusText);
  }
  return result.data;
}

export default function Login() {
  const [register, setRegister] = useState(params.get("mode") === "register");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const next = returnUrl();
  const lang = next.searchParams.get("lang") || (location.pathname.startsWith("/en/") ? "en" : navigator.language);
  const t = (zh, en) => lang.startsWith("zh") ? zh : en;
  const title = register ? t("创建本地账号", "Create a local account") : t("登录工作台", "Sign in to your workspace");

  async function enter(event, guest = false) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      let session;
      if (guest) {
        session = await post("/api/public/guest-session");
      } else {
        const { email, password, displayName } = Object.fromEntries(new FormData(event.currentTarget));
        const credentials = { email, password, guestToken };
        if (register) {
          const account = await post("/api/auth/register", { ...credentials, displayName });
          if (account.verificationRequired) {
            setRegister(false);
            throw new Error(t("请先通过邮箱验证，再登录。", "Verify your email before signing in."));
          }
          session = account;
        }
        if (!session?.accessToken) session = await post("/api/auth/login", credentials);
      }
      if (!session?.accessToken) throw new Error(t("未收到登录令牌", "Missing session token"));
      sessionStorage.setItem(AUTH_TOKEN_STORAGE_KEY, session.accessToken);
      clearLocalSessionSignedOut();
      location.replace(next.href);
    } catch (reason) {
      setError(reason.message);
      setBusy(false);
    }
  }

  return <main className="local-login">
    <form onSubmit={enter}>
      <strong>AITable</strong>
      <h1>{title}</h1>
      {register && <p>{t("本地模式不验证邮箱归属，仅限可信环境使用。", "Local accounts use unverified email addresses. Only use this mode in a trusted environment.")}</p>}
      {register && <label>{t("显示名称", "Display name")}<input name="displayName" required maxLength={80} autoComplete="nickname" /></label>}
      <label>{t("邮箱", "Email")}<input name="email" type="email" required maxLength={254} autoComplete="username" /></label>
      <label>{t("密码（至少 8 位）", "Password (8+ characters)")}<input name="password" type="password" required minLength={8} maxLength={128} autoComplete={register ? "new-password" : "current-password"} /></label>
      {error && <p role="alert">{error}</p>}
      <button disabled={busy}>{busy ? "…" : title}</button>
      <button className="secondary" disabled={busy} type="button" onClick={() => { setRegister(!register); setError(""); }}>
        {register ? t("已有账号？登录", "Already registered? Sign in") : t("创建本地账号", "Create a local account")}
      </button>
      {!register && !guestToken && <button type="button" className="secondary" disabled={busy} onClick={e => enter(e, true)}>
        {t("使用临时访客工作区", "Try a temporary guest workspace")}
      </button>}
    </form>
  </main>;
}
