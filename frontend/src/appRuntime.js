import { AGENT_CONFIG_STORAGE_KEY, DEFAULT_AGENT_CONFIG } from "./appConfig.js";

export function nextTxId(prefix) {
  return `${prefix}_${Date.now()}`;
}

export function getOrCreatePlanApplyTxId(plan, createId) {
  if (!plan || typeof plan !== "object") {
    return createId();
  }
  if (!plan.transaction || typeof plan.transaction !== "object") {
    plan.transaction = {};
  }
  if (!plan.transaction.id) {
    plan.transaction.id = createId();
  }
  return plan.transaction.id;
}

export function buildAgentRetryKey({ workspaceId, conversationId, tableId, prompt }) {
  return [
    workspaceId || "-",
    conversationId || "-",
    tableId || "-",
    String(prompt || "").trim(),
  ].join("\n");
}

export function getAgentRetryStorageKey(retryKey) {
  let retryHash = 5381;
  for (let index = 0; index < retryKey.length; index += 1) {
    retryHash = ((retryHash << 5) + retryHash) ^ retryKey.charCodeAt(index);
  }
  return `aitable.agent.retry.${(retryHash >>> 0).toString(36)}`;
}

export function getOrCreateAgentRetryRequestId({
  retryKey,
  memory,
  storage,
  createId,
}) {
  const storageKey = getAgentRetryStorageKey(retryKey);
  let requestId = memory?.get(retryKey) || "";
  if (!requestId && storage) {
    try {
      requestId = storage.getItem(storageKey) || "";
    } catch {
      // Storage may be unavailable; continue with the in-memory map.
    }
  }
  if (!requestId) {
    requestId = createId();
  }
  memory?.set(retryKey, requestId);
  if (storage) {
    try {
      storage.setItem(storageKey, requestId);
    } catch {
      // Ignore persistence failures.
    }
  }
  return requestId;
}

export function clearAgentRetryRequestId({ retryKey, memory, storage }) {
  memory?.delete(retryKey);
  if (storage) {
    try {
      storage.removeItem(getAgentRetryStorageKey(retryKey));
    } catch {
      // Ignore persistence cleanup failures.
    }
  }
}

export function readAgentConfig() {
  try {
    const raw = window.localStorage.getItem(AGENT_CONFIG_STORAGE_KEY);
    if (!raw) {
      return { ...DEFAULT_AGENT_CONFIG };
    }
    const storedConfig = JSON.parse(raw);
    if (!storedConfig.version && storedConfig.mode === "builtin") {
      storedConfig.mode = "hosted";
    }
    return {
      ...DEFAULT_AGENT_CONFIG,
      ...storedConfig,
    };
  } catch {
    return { ...DEFAULT_AGENT_CONFIG };
  }
}

export function writeAgentConfig(config) {
  try {
    window.localStorage.setItem(AGENT_CONFIG_STORAGE_KEY, JSON.stringify(config));
  } catch {
    // ignore local persistence errors in playground mode
  }
}

export function readEnvelope(json) {
  return {
    code: json?.code ?? 1,
    message: json?.message ?? "unknown",
    data: json?.data ?? null,
  };
}

export function isEnvelopeSuccess(json) {
  const envelope = readEnvelope(json);
  return (
    envelope.code === 0 &&
    !envelope.data?.error &&
    envelope.data?.type !== "conflict"
  );
}

export function shouldRetainPendingPlanAfterApply(json) {
  const envelope = readEnvelope(json);
  const errorType = envelope.data?.error?.type;
  return (
    !isEnvelopeSuccess(envelope) &&
    ["auth", "permission_denied"].includes(errorType)
  );
}

export function getPlanContextMismatchForContext(
  plan,
  {
    workspaceId,
    tableId,
    contextEpoch,
    lang = "en",
  },
) {
  if (!plan || typeof plan !== "object") {
    return "";
  }
  if (plan.workspaceId && workspaceId && plan.workspaceId !== workspaceId) {
    return lang === "zh"
      ? "这个待执行计划来自另一个 workspace。请在当前表格重新生成计划。"
      : "This pending plan belongs to another workspace. Generate a new plan for the current table.";
  }
  if (
    plan.kind !== "transaction" &&
    plan.tableId &&
    tableId &&
    plan.tableId !== tableId
  ) {
    return lang === "zh"
      ? "这个待执行计划来自另一个表格。切换表格后需要重新生成计划。"
      : "This pending plan belongs to another table. Generate a new plan after switching tables.";
  }
  if (plan.contextEpoch !== undefined && plan.contextEpoch !== contextEpoch) {
    return lang === "zh"
      ? "上下文已经切换过。请基于当前表格重新生成计划。"
      : "The active context has changed. Generate a new plan for the current table.";
  }
  return "";
}

export function makeClientEnvelope(message, error = null) {
  return {
    code: 1,
    message,
    data: error ? { error } : null,
  };
}

export function prettyJson(value) {
  if (!value) {
    return "No data";
  }
  return JSON.stringify(value, null, 2);
}
