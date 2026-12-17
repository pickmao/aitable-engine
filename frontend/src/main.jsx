import React from "react";
import ReactDOM from "react-dom/client";
import { redirectToLoginIfNeeded } from "./authGate.js";
import "./styles.css";

const isPublicFormRoute = /^\/f\/[^/]+\/?$/.test(window.location.pathname);

const isLogin = /^\/(?:en\/)?login\/?$/.test(location.pathname);

async function renderApp() {
  const Component = isLogin
    ? (await import("./Login.jsx")).default
    : isPublicFormRoute
    ? (await import("./PublicFormPage.jsx")).default
    : (await import("./App.jsx")).default;
  ReactDOM.createRoot(document.getElementById("root")).render(
    <React.StrictMode><Component /></React.StrictMode>,
  );
}

if (isLogin || isPublicFormRoute || !redirectToLoginIfNeeded()) renderApp();
