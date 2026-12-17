import { redirectToLogin } from "./authGate.js";
import { readAgentStream } from "./agentStream.js";

const API_BASE =
  import.meta.env.VITE_API_BASE_URL ?? "";
const DEFAULT_DEBUG_USER_ID =
  import.meta.env.VITE_DEBUG_USER_ID ||
  (import.meta.env.DEV ? "playground_owner" : "");

let apiClientAuth = {
  token: "",
  debugUserId: DEFAULT_DEBUG_USER_ID,
};

export function setApiClientAuth(nextAuth = {}) {
  apiClientAuth = {
    token: nextAuth.token || "",
    debugUserId: nextAuth.debugUserId || DEFAULT_DEBUG_USER_ID,
  };
}

function buildAuthHeaders() {
  const authHeaders = {};
  if (apiClientAuth.token) {
    authHeaders.Authorization = `Bearer ${apiClientAuth.token}`;
  } else if (apiClientAuth.debugUserId) {
    authHeaders["X-Debug-User-Id"] = apiClientAuth.debugUserId;
  }
  return authHeaders;
}

export async function request(path, options = {}) {
  const { timeoutMs = 45000, ...fetchOptions } = options;
  const authHeaders = buildAuthHeaders();

  const controller = new AbortController();
  const timeoutId = globalThis.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...authHeaders,
        ...(fetchOptions.headers || {}),
      },
      ...fetchOptions,
      signal: fetchOptions.signal || controller.signal,
    });

    if (response.status === 401 && redirectToLogin()) {
      throw new Error("Authentication expired. Redirecting to login.");
    }
    const json = await response.json();
    return json;
  } catch (error) {
    if (error?.name === "AbortError") {
      throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)}s: ${path}`);
    }
    throw error;
  } finally {
    globalThis.clearTimeout(timeoutId);
  }
}

async function publicRequest(path, options = {}) {
  const { timeoutMs = 45000, ...fetchOptions } = options;
  const controller = new AbortController();
  const timeoutId = globalThis.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...(fetchOptions.headers || {}),
      },
      ...fetchOptions,
      signal: fetchOptions.signal || controller.signal,
    });
    const json = await response.json();
    return { ...json, httpStatus: response.status };
  } catch (error) {
    if (error?.name === "AbortError") {
      throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)}s: ${path}`);
    }
    throw error;
  } finally {
    globalThis.clearTimeout(timeoutId);
  }
}

export async function requestBlob(path, options = {}) {
  const { timeoutMs = 120000, ...fetchOptions } = options;
  const controller = new AbortController();
  const timeoutId = globalThis.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      headers: {
        ...buildAuthHeaders(),
        ...(fetchOptions.headers || {}),
      },
      ...fetchOptions,
      signal: fetchOptions.signal || controller.signal,
    });
    if (response.status === 401 && redirectToLogin()) {
      throw new Error("Authentication expired. Redirecting to login.");
    }
    if (!response.ok) {
      const contentType = response.headers.get("content-type") || "";
      let payload = null;
      if (contentType.includes("application/json")) {
        try {
          payload = await response.json();
        } catch {
          payload = null;
        }
      }
      const message = payload?.message || `Download failed with HTTP ${response.status}.`;
      const error = new Error(message);
      error.status = response.status;
      error.errorType = payload?.data?.error?.type || "download_failed";
      error.payload = payload;
      throw error;
    }
    return {
      blob: await response.blob(),
      contentDisposition: response.headers.get("content-disposition") || "",
      sourceVersion: response.headers.get("x-aitable-source-version") || "",
    };
  } catch (error) {
    if (error?.name === "AbortError") {
      throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)}s: ${path}`);
    }
    throw error;
  } finally {
    globalThis.clearTimeout(timeoutId);
  }
}

export async function requestFormData(path, formData, options = {}) {
  const { timeoutMs = 120000, ...fetchOptions } = options;
  const controller = new AbortController();
  const timeoutId = globalThis.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      method: "POST",
      headers: {
        ...buildAuthHeaders(),
        ...(fetchOptions.headers || {}),
      },
      ...fetchOptions,
      body: formData,
      signal: fetchOptions.signal || controller.signal,
    });

    if (response.status === 401 && redirectToLogin()) {
      throw new Error("Authentication expired. Redirecting to login.");
    }
    return await response.json();
  } catch (error) {
    if (error?.name === "AbortError") {
      throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)}s: ${path}`);
    }
    throw error;
  } finally {
    globalThis.clearTimeout(timeoutId);
  }
}

export function bootstrapTableV2(tableId, table, { workspaceId } = {}) {
  return request("/api/v2/table/bootstrap", {
    method: "POST",
    body: JSON.stringify({
      tableId,
      workspaceId,
      table,
    }),
  });
}

export function importExcelTableV2(
  file,
  {
    workspaceId,
    tableName,
    sheetName,
    headerRow,
    startRow,
    endRow,
    startCol,
    endCol,
    skipRows,
    columnTypes,
    mergeCellStrategy,
  } = {},
) {
  const formData = new FormData();
  formData.append("file", file);
  if (workspaceId) {
    formData.append("workspaceId", workspaceId);
  }
  if (tableName) {
    formData.append("tableName", tableName);
  }
  if (sheetName) {
    formData.append("sheetName", sheetName);
  }
  if (headerRow) {
    formData.append("headerRow", String(headerRow));
  }
  if (startRow) {
    formData.append("startRow", String(startRow));
  }
  if (endRow) {
    formData.append("endRow", String(endRow));
  }
  if (startCol) {
    formData.append("startCol", String(startCol));
  }
  if (endCol) {
    formData.append("endCol", String(endCol));
  }
  if (skipRows) {
    formData.append("skipRows", String(skipRows));
  }
  if (Array.isArray(columnTypes) && columnTypes.length) {
    formData.append("columnTypes", JSON.stringify(columnTypes));
  }
  if (mergeCellStrategy) {
    formData.append("mergeCellStrategy", mergeCellStrategy);
  }
  return requestFormData("/api/v2/table/import/excel", formData);
}

export function importExcelWorkbookV2(
  file,
  {
    workspaceId,
    tableName,
    sheetNames,
    headerRow,
    startRow,
    endRow,
    startCol,
    endCol,
    skipRows,
    columnTypes,
    mergeCellStrategy,
    sheetOptions,
  } = {},
) {
  const formData = new FormData();
  formData.append("file", file);
  if (workspaceId) {
    formData.append("workspaceId", workspaceId);
  }
  if (tableName) {
    formData.append("tableName", tableName);
  }
  (sheetNames || []).forEach((sheetName) => {
    if (sheetName) {
      formData.append("sheetNames", sheetName);
    }
  });
  if (headerRow) {
    formData.append("headerRow", String(headerRow));
  }
  if (startRow) {
    formData.append("startRow", String(startRow));
  }
  if (endRow) {
    formData.append("endRow", String(endRow));
  }
  if (startCol) {
    formData.append("startCol", String(startCol));
  }
  if (endCol) {
    formData.append("endCol", String(endCol));
  }
  if (skipRows) {
    formData.append("skipRows", String(skipRows));
  }
  if (Array.isArray(columnTypes) && columnTypes.length) {
    formData.append("columnTypes", JSON.stringify(columnTypes));
  }
  if (mergeCellStrategy) {
    formData.append("mergeCellStrategy", mergeCellStrategy);
  }
  if (sheetOptions && Object.keys(sheetOptions).length) {
    formData.append("sheetOptions", JSON.stringify(sheetOptions));
  }
  return requestFormData("/api/v2/table/import/excel/batch", formData);
}

export function preflightExcelImportV2(
  file,
  {
    workspaceId,
    tableName,
    sheetNames,
    headerRow,
    startRow,
    endRow,
    startCol,
    endCol,
    skipRows,
    columnTypes,
    mergeCellStrategy,
    sheetOptions,
    workbookMode,
    sheetSelectionConfirmed = false,
  } = {},
) {
  const formData = new FormData();
  formData.append("file", file);
  if (workspaceId) formData.append("workspaceId", workspaceId);
  if (tableName) formData.append("tableName", tableName);
  if (workbookMode === "template") formData.append("workbookMode", workbookMode);
  (sheetNames || []).forEach((sheetName) => {
    if (sheetName) formData.append("sheetNames", sheetName);
  });
  [
    ["headerRow", headerRow],
    ["startRow", startRow],
    ["endRow", endRow],
    ["startCol", startCol],
    ["endCol", endCol],
    ["skipRows", skipRows],
  ].forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      formData.append(key, String(value));
    }
  });
  if (Array.isArray(columnTypes) && columnTypes.length) {
    formData.append("columnTypes", JSON.stringify(columnTypes));
  }
  if (mergeCellStrategy) formData.append("mergeCellStrategy", mergeCellStrategy);
  if (sheetOptions && Object.keys(sheetOptions).length) {
    formData.append("sheetOptions", JSON.stringify(sheetOptions));
  }
  formData.append("sheetSelectionConfirmed", String(Boolean(sheetSelectionConfirmed)));
  return requestFormData("/api/v2/table/import/excel/preflight", formData);
}

export function getExcelImportPlanV2(importId) {
  return request(`/api/v2/table/import/excel/plans/${encodeURIComponent(importId)}`);
}

export function approveExcelImportPlanV2(importId, planVersion) {
  return request(`/api/v2/table/import/excel/plans/${encodeURIComponent(importId)}/approve`, {
    method: "POST",
    body: JSON.stringify({ planVersion }),
  });
}

export function publishExcelImportPlanV2(
  importId,
  { planVersion, warningsAcknowledged, sheetSelectionConfirmed },
) {
  return request(`/api/v2/table/import/excel/plans/${encodeURIComponent(importId)}/publish`, {
    method: "POST",
    timeoutMs: 120000,
    body: JSON.stringify({ planVersion, warningsAcknowledged, sheetSelectionConfirmed }),
  });
}

export function previewExcelImportV2(
  file,
  {
    tableName,
    sheetName,
    headerRow,
    startRow,
    endRow,
    startCol,
    endCol,
    skipRows,
    sampleLimit = 10,
    mergeCellStrategy,
    workspaceId,
  } = {},
) {
  const formData = new FormData();
  formData.append("file", file);
  if (workspaceId) {
    formData.append("workspaceId", workspaceId);
  }
  if (tableName) {
    formData.append("tableName", tableName);
  }
  if (sheetName) {
    formData.append("sheetName", sheetName);
  }
  if (headerRow) {
    formData.append("headerRow", String(headerRow));
  }
  if (startRow) {
    formData.append("startRow", String(startRow));
  }
  if (endRow) {
    formData.append("endRow", String(endRow));
  }
  if (startCol) {
    formData.append("startCol", String(startCol));
  }
  if (endCol) {
    formData.append("endCol", String(endCol));
  }
  if (skipRows) {
    formData.append("skipRows", String(skipRows));
  }
  if (sampleLimit) {
    formData.append("sampleLimit", String(sampleLimit));
  }
  if (mergeCellStrategy) {
    formData.append("mergeCellStrategy", mergeCellStrategy);
  }
  return requestFormData("/api/v2/table/import/excel/preview", formData);
}

export function listExcelImportAuditEventsV2({ workspaceId, action, limit = 20 } = {}) {
  const search = new URLSearchParams();
  if (workspaceId) {
    search.set("workspaceId", workspaceId);
  }
  if (action) {
    search.set("action", action);
  }
  search.set("limit", String(limit));
  return request(`/api/v2/table/import/excel/audit?${search.toString()}`);
}

export function getTableV2(tableId) {
  return request(`/api/v2/table/${tableId}`);
}

export function getTableVersionV2(tableId) {
  return request(`/api/v2/table/${tableId}/version`);
}

export function getHistoryV2(tableId) {
  return request(`/api/v2/table/${tableId}/history`);
}

export function exportTableExcelV2(tableId) {
  return requestBlob(`/api/v2/table/${tableId}/export.xlsx`);
}

export function listTablesV2(query = "", limit = 20, { workspaceId, offset = 0 } = {}) {
  const search = new URLSearchParams();
  if (query) {
    search.set("query", query);
  }
  if (workspaceId) {
    search.set("workspaceId", workspaceId);
  }
  search.set("limit", String(limit));
  search.set("offset", String(offset));
  return request(`/api/v2/tables?${search.toString()}`);
}

export function listWorkspacesV2(limit = 50, offset = 0) {
  const search = new URLSearchParams();
  search.set("limit", String(limit));
  search.set("offset", String(offset));
  return request(`/api/v2/workspaces?${search.toString()}`);
}

export function deleteWorkspaceV2(workspaceId, confirmationName) {
  return request(`/api/v2/workspaces/${encodeURIComponent(workspaceId)}`, {
    method: "DELETE",
    body: JSON.stringify({ confirmationName }),
  });
}

export function listWorkspaceMembersV2(workspaceId) {
  return request(`/api/v2/workspaces/${workspaceId}/members`);
}

export function createWorkspaceInviteV2(workspaceId, payload) {
  return request(`/api/v2/workspaces/${workspaceId}/invites`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateWorkspaceMemberV2(workspaceId, userId, role) {
  return request(`/api/v2/workspaces/${workspaceId}/members/${userId}`, {
    method: "PATCH",
    body: JSON.stringify({ role }),
  });
}

export function removeWorkspaceMemberV2(workspaceId, userId) {
  return request(`/api/v2/workspaces/${workspaceId}/members/${userId}`, {
    method: "DELETE",
  });
}

export function acceptWorkspaceInviteV2(token) {
  return request("/api/v2/workspace-invites/accept", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

export function getTableEditLeaseV2(tableId) {
  return request(`/api/v2/table/${tableId}/edit-lease`);
}

export function acquireTableEditLeaseV2(tableId, { force = false } = {}) {
  return request(`/api/v2/table/${tableId}/edit-lease/acquire`, {
    method: "POST",
    body: JSON.stringify({ force }),
  });
}

export function renewTableEditLeaseV2(tableId, lease) {
  return request(`/api/v2/table/${tableId}/edit-lease/renew`, {
    method: "POST",
    body: JSON.stringify({
      leaseId: lease.leaseId,
      fencingToken: lease.fencingToken,
    }),
  });
}

export function releaseTableEditLeaseV2(tableId, lease) {
  return request(`/api/v2/table/${tableId}/edit-lease/release`, {
    method: "POST",
    body: JSON.stringify({
      leaseId: lease.leaseId,
      fencingToken: lease.fencingToken,
    }),
  });
}

export function createCollectionFormDraftV2(payload) {
  return request("/api/v2/forms/drafts", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listCollectionFormsV2(tableId) {
  return request(`/api/v2/table/${encodeURIComponent(tableId)}/forms`);
}

export function getCollectionFormV2(formId) {
  return request(`/api/v2/forms/${encodeURIComponent(formId)}`);
}

export function updateCollectionFormDraftV2(formId, payload) {
  return request(`/api/v2/forms/${encodeURIComponent(formId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function publishCollectionFormV2(formId) {
  return request(`/api/v2/forms/${encodeURIComponent(formId)}/publish`, { method: "POST" });
}

export function closeCollectionFormV2(formId) {
  return request(`/api/v2/forms/${encodeURIComponent(formId)}/close`, { method: "POST" });
}

export function getPublicCollectionFormV2(token) {
  return publicRequest(`/api/public/forms/${encodeURIComponent(token)}`);
}

export function submitPublicCollectionFormV2(token, payload) {
  return publicRequest(`/api/public/forms/${encodeURIComponent(token)}/submissions`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getWorkspaceContextV2({ workspaceId, conversationId, activeTableId } = {}) {
  const search = new URLSearchParams();
  if (workspaceId) {
    search.set("workspaceId", workspaceId);
  }
  if (conversationId) {
    search.set("conversationId", conversationId);
  }
  if (activeTableId) {
    search.set("activeTableId", activeTableId);
  }
  const suffix = search.toString() ? `?${search.toString()}` : "";
  return request(`/api/v2/workspace/context${suffix}`);
}

export function getAuthSession() {
  return request("/api/auth/me");
}

export function updateAccountProfile({ displayName }) {
  return request("/api/auth/me", {
    method: "PATCH",
    body: JSON.stringify({ displayName }),
  });
}

export function logoutAccount() {
  return request("/api/auth/logout", { method: "POST", body: "{}" });
}

export function switchTableV2(tableId, { workspaceId, conversationId } = {}) {
  const search = new URLSearchParams();
  if (workspaceId) {
    search.set("workspaceId", workspaceId);
  }
  if (conversationId) {
    search.set("conversationId", conversationId);
  }
  const suffix = search.toString() ? `?${search.toString()}` : "";
  return request(`/api/v2/table/${tableId}/switch${suffix}`, {
    method: "POST",
  });
}

export function deleteTableV2(
  tableId,
  { confirmationName, workspaceId, conversationId } = {},
) {
  return request(`/api/v2/table/${encodeURIComponent(tableId)}`, {
    method: "DELETE",
    body: JSON.stringify({
      confirmationName,
      workspaceId,
      conversationId,
    }),
  });
}

export function getPreviewSummaryV2(tableId) {
  return request(`/api/v2/table/${tableId}/preview/summary`);
}

export function getPreviewWindowV2(tableId, params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null) {
      return;
    }
    search.set(key, String(value));
  });
  const suffix = search.toString() ? `?${search.toString()}` : "";
  return request(`/api/v2/table/${tableId}/preview${suffix}`);
}

export function previewTransactionV2(tableId, payload) {
  return request(`/api/v2/table/${tableId}/preview-tx`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getPreviewDiffPageV2(previewId, tableId, { offset = 0, limit = 50 } = {}) {
  const search = new URLSearchParams();
  search.set("offset", String(offset));
  search.set("limit", String(limit));
  return request(`/api/v2/preview/${previewId}/tables/${tableId}?${search.toString()}`);
}

export function discardPreviewV2(previewId) {
  return request(`/api/v2/preview/${previewId}`, {
    method: "DELETE",
  });
}

export function createChangeSetV2(tableId, payload) {
  return request(`/api/v2/table/${tableId}/change-sets`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getChangeSetV2(changeSetId) {
  return request(`/api/v2/change-sets/${changeSetId}`);
}

function parseSseMessage(block) {
  const lines = block.replace(/\r/g, "").split("\n");
  const data = [];
  let eventType = "message";
  for (const line of lines) {
    if (line.startsWith("event:")) eventType = line.slice(6).trim();
    if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
  }
  if (!data.length) return null;
  const payload = JSON.parse(data.join("\n"));
  return { ...payload, type: payload.type || eventType };
}

export function subscribeTableEventsV2(
  tableId,
  { after = null, onEvent, onStatus } = {},
) {
  const controller = new AbortController();
  let stopped = false;
  let cursor = after != null && Number.isFinite(Number(after)) ? Number(after) : null;

  async function connect() {
    let retryMs = 1000;
    while (!stopped) {
      try {
        const search = new URLSearchParams();
        if (cursor !== null) search.set("after", String(cursor));
        const suffix = search.toString();
        const response = await fetch(
          `${API_BASE}/api/v2/table/${encodeURIComponent(tableId)}/events${suffix ? `?${suffix}` : ""}`,
          {
            headers: { ...buildAuthHeaders(), Accept: "text/event-stream" },
            signal: controller.signal,
          },
        );
        if (response.status === 401 && redirectToLogin()) {
          throw new Error("Authentication expired. Redirecting to login.");
        }
        if (!response.ok || !response.body) {
          throw new Error(`Table event stream failed with HTTP ${response.status}`);
        }
        onStatus?.({ state: "connected" });
        retryMs = 1000;
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        while (!stopped) {
          const { value, done } = await reader.read();
          buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
          const blocks = buffer.replace(/\r\n/g, "\n").split("\n\n");
          buffer = blocks.pop() || "";
          for (const block of blocks) {
            if (!block || block.startsWith(":")) continue;
            const event = parseSseMessage(block);
            if (!event) continue;
            if (Number.isFinite(Number(event.sequence))) cursor = Number(event.sequence);
            await onEvent?.(event);
          }
          if (done) break;
        }
      } catch (error) {
        if (stopped || error?.name === "AbortError") break;
        onStatus?.({ state: "reconnecting", error });
      }
      if (!stopped) {
        await new Promise((resolve) => globalThis.setTimeout(resolve, retryMs));
        retryMs = Math.min(retryMs * 2, 10000);
      }
    }
  }

  connect();
  return () => {
    stopped = true;
    controller.abort();
  };
}

export function createUndoChangeSetV2(tableId, payload = {}) {
  return request(`/api/v2/table/${tableId}/change-sets/undo`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function createRedoChangeSetV2(tableId, payload = {}) {
  return request(`/api/v2/table/${tableId}/change-sets/redo`, { method: "POST", body: JSON.stringify(payload) });
}

export function reviewChangeSetV2(changeSetId, payload) {
  return request(`/api/v2/change-sets/${changeSetId}/review`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function commitChangeSetV2(changeSetId, payload = {}) {
  return request(`/api/v2/change-sets/${changeSetId}/commit`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getHostedAgentRuntimeV2() {
  return request("/api/v2/agent/runtime");
}

export async function runHostedAgentChatV2(payload, { onEvent } = {}) {
  if (onEvent) {
    const controller = new AbortController();
    const timeout = globalThis.setTimeout(() => controller.abort(), 240000);
    try {
      const response = await fetch(`${API_BASE}/api/v2/agent/chat`, {
        method: "POST",
        headers: { ...buildAuthHeaders(), "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      if (response.status === 401 && redirectToLogin()) {
        throw new Error("Authentication expired. Redirecting to login.");
      }
      if (!response.headers.get("content-type")?.includes("text/event-stream")) {
        return await response.json();
      }
      return await readAgentStream(response, onEvent);
    } catch (error) {
      if (error?.name === "AbortError") throw new Error("AI 响应超时，请检查表格状态后重试。");
      throw error;
    } finally {
      globalThis.clearTimeout(timeout);
    }
  }
  return request("/api/v2/agent/chat", {
    method: "POST",
    timeoutMs: 240000,
    body: JSON.stringify(payload),
  });
}

export function getDebugWorkspaceStateV2(workspaceId, { conversationId } = {}) {
  const search = new URLSearchParams();
  if (conversationId) {
    search.set("conversationId", conversationId);
  }
  const suffix = search.toString() ? `?${search.toString()}` : "";
  return request(`/api/v2/debug/workspace/${workspaceId}/state${suffix}`);
}

export function getDebugConversationTraceV2(conversationId) {
  return request(`/api/v2/debug/conversation/${conversationId}/trace`);
}

export function getDebugPreviewDiffV2(previewId, { tableId, offset = 0, limit = 50 } = {}) {
  const search = new URLSearchParams();
  if (tableId) {
    search.set("tableId", tableId);
  }
  search.set("offset", String(offset));
  search.set("limit", String(limit));
  return request(`/api/v2/debug/preview/${previewId}/diff?${search.toString()}`);
}

export function runDebugTestcaseV2(payload) {
  return request("/api/v2/debug/testcase/run", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function replayTableV2(tableId) {
  return request(`/api/v2/table/${tableId}/replay`);
}

export function applyTransactionV2(tableId, payload) {
  return request(`/api/v2/table/${tableId}/tx`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function undoTransactionV2(tableId, txId) {
  return request(`/api/v2/table/${tableId}/undo`, {
    method: "POST",
    body: JSON.stringify(txId ? { id: txId } : {}),
  });
}

export { API_BASE };
