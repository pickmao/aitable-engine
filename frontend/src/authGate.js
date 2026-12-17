export const AUTH_TOKEN_STORAGE_KEY = "aitable.singleUserToken";
export const LOCAL_SIGNED_OUT_STORAGE_KEY = "aitable.localSignedOut";

function configuredLoginUrl() {
  return import.meta.env?.VITE_LOGIN_URL || "/login";
}

export function getHomeUrl({
  homeUrl = import.meta.env?.VITE_HOME_URL || "/",
  location = globalThis.window?.location,
} = {}) {
  if (!location) {
    return homeUrl;
  }
  try {
    return new URL(homeUrl, location.origin).toString();
  } catch {
    return "/";
  }
}

function readStoredToken(storage) {
  try {
    return storage?.getItem(AUTH_TOKEN_STORAGE_KEY) || "";
  } catch {
    return "";
  }
}

function suppliedToken(location) {
  const query = new URLSearchParams(location?.search || "");
  const hash = new URLSearchParams((location?.hash || "").replace(/^#/, ""));
  return hash.get("token") || query.get("token") || "";
}

export function hasBrowserAuthToken({
  location = globalThis.window?.location,
  storage = globalThis.window?.sessionStorage,
} = {}) {
  return Boolean(suppliedToken(location) || readStoredToken(storage));
}

export function buildLoginRedirectUrl({
  loginUrl = configuredLoginUrl(),
  nextUrl = globalThis.window?.location?.href || "",
  baseUrl = globalThis.window?.location?.origin || "http://localhost",
} = {}) {
  if (!loginUrl) {
    return "";
  }
  const target = new URL(loginUrl, baseUrl);
  if (nextUrl) {
    try {
      const next = new URL(nextUrl, baseUrl);
      if (next.searchParams.get("lang") === "en" && !/^\/en(?=\/|$)/.test(target.pathname)) {
        target.pathname = `/en${target.pathname === "/" ? "" : target.pathname}`;
      }
    } catch {
      // Keep the configured login URL when the return URL is malformed.
    }
  }
  if (nextUrl) {
    target.searchParams.set("next", nextUrl);
  }
  return target.toString();
}

export function clearStoredAuthToken(storage = globalThis.window?.sessionStorage) {
  try {
    storage?.removeItem(AUTH_TOKEN_STORAGE_KEY);
  } catch {
    // Storage may be blocked in embedded or privacy-restricted contexts.
  }
}

export function isLocalSessionSignedOut(storage = globalThis.window?.sessionStorage) {
  try {
    return storage?.getItem(LOCAL_SIGNED_OUT_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

export function markLocalSessionSignedOut(storage = globalThis.window?.sessionStorage) {
  clearStoredAuthToken(storage);
  try {
    storage?.setItem(LOCAL_SIGNED_OUT_STORAGE_KEY, "true");
  } catch {
    // Storage may be blocked in embedded or privacy-restricted contexts.
  }
}

export function clearLocalSessionSignedOut(storage = globalThis.window?.sessionStorage) {
  try {
    storage?.removeItem(LOCAL_SIGNED_OUT_STORAGE_KEY);
  } catch {
    // Storage may be blocked in embedded or privacy-restricted contexts.
  }
}

export function redirectToLoginIfNeeded({
  loginUrl = configuredLoginUrl(),
  location = globalThis.window?.location,
  storage = globalThis.window?.sessionStorage,
} = {}) {
  if (!loginUrl || !location || hasBrowserAuthToken({ location, storage })) {
    return false;
  }
  const target = buildLoginRedirectUrl({
    loginUrl,
    nextUrl: location.href,
    baseUrl: location.origin,
  });
  location.replace(target);
  return true;
}

export function redirectToLogin({
  loginUrl = configuredLoginUrl(),
  location = globalThis.window?.location,
  storage = globalThis.window?.sessionStorage,
  nextUrl,
} = {}) {
  if (!loginUrl || !location) {
    return false;
  }
  clearStoredAuthToken(storage);
  const target = buildLoginRedirectUrl({
    loginUrl,
    nextUrl: nextUrl || `${location.origin}${location.pathname}${location.search}`,
    baseUrl: location.origin,
  });
  location.assign(target);
  return true;
}

export function redirectToRegistration({
  loginUrl = configuredLoginUrl(),
  location = globalThis.window?.location,
  storage = globalThis.window?.sessionStorage,
} = {}) {
  if (!loginUrl || !location) {
    return false;
  }
  const guestToken = readStoredToken(storage);
  const currentUrl = `${location.origin}${location.pathname}${location.search}`;
  const target = new URL(buildLoginRedirectUrl({
    loginUrl,
    nextUrl: currentUrl,
    baseUrl: location.origin,
  }));
  target.searchParams.set("mode", "register");
  if (guestToken) {
    const hash = new URLSearchParams();
    hash.set("guestToken", guestToken);
    target.hash = hash.toString();
  }
  location.assign(target.toString());
  return true;
}

export function isLoginGateEnabled() {
  return Boolean(configuredLoginUrl());
}
