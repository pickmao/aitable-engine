import { QUICK_ACTIONS } from "./appConfig.js";
import { DEMO_TABLE_ID } from "./demoTable.js";

export function alignPlanSummaryConfirmationId(summary, confirmationId) {
  if (typeof summary !== "string" || typeof confirmationId !== "string" || !confirmationId) {
    return summary;
  }
  return summary.replace(
    /\b(?:prv|cs)_[A-Za-z0-9][A-Za-z0-9_-]*\b/g,
    () => confirmationId,
  );
}

export function parseEmbedConfig() {
  const viteEnv = import.meta.env || {};
  const params = new URLSearchParams(window.location.search);
  const hashParams = new URLSearchParams((window.location.hash || "").replace(/^#/, ""));
  const pathname = window.location.pathname || "/";
  const mode = params.get("mode") === "view" ? "view" : "edit";
  const tokenStorageKey = "aitable.singleUserToken";
  const suppliedToken = hashParams.get("token") || params.get("token") || "";
  if (suppliedToken) {
    try {
      window.sessionStorage.setItem(tokenStorageKey, suppliedToken);
    } catch {
      // Some third-party iframe policies deny storage; the supplied token still works.
    }
    params.delete("token");
    hashParams.delete("token");
    const nextQuery = params.toString();
    const nextHash = hashParams.toString();
    window.history.replaceState(
      null,
      "",
      `${pathname}${nextQuery ? `?${nextQuery}` : ""}${nextHash ? `#${nextHash}` : ""}`,
    );
  }
  let storedToken = "";
  try {
    storedToken = window.sessionStorage.getItem(tokenStorageKey) || "";
  } catch {
    // Keep the page usable for the current request when storage is unavailable.
  }
  const isEmbed =
    pathname.startsWith("/embed") ||
    params.get("embed") === "1" ||
    params.get("embed") === "true";

  return {
    isEmbed,
    mode,
    lang: params.get("lang") || "",
    tableId: params.get("tableId") || DEMO_TABLE_ID,
    workspaceId: params.get("workspaceId") || "",
    conversationId: params.get("conversationId") || "",
    debug:
      params.get("debug") === "1" ||
      params.get("debug") === "true" ||
      params.get("testMode") === "1" ||
      params.get("testMode") === "true",
    token: suppliedToken || storedToken,
    debugUserId:
      params.get("debugUserId") ||
      params.get("userId") ||
      viteEnv.VITE_DEBUG_USER_ID ||
      (viteEnv.DEV ? "playground_owner" : ""),
    autoBootstrap: params.get("autobootstrap") === "1",
    title: params.get("title") || "",
  };
}

export function detectLang(preferred) {
  if (preferred === "zh" || preferred === "zh-CN" || preferred === "en") {
    return preferred === "zh-CN" ? "zh" : preferred;
  }
  try {
    const storedLocale = window.localStorage.getItem("aitable.locale");
    if (storedLocale === "en" || storedLocale === "zh" || storedLocale === "zh-CN") {
      return storedLocale === "en" ? "en" : "zh";
    }
  } catch {
    // Fall back to browser language when storage is unavailable.
  }
  const browserLang = (window.navigator.language || "").toLowerCase();
  if (browserLang.startsWith("zh")) {
    return "zh";
  }
  return "en";
}

export function detectPageMode() {
  const page = new URLSearchParams(window.location.search).get("page");
  if (page === "agent" || page === "engine" || page === "user") {
    return page;
  }
  return "user";
}

export function postEmbedEvent(type, payload = {}) {
  if (window.parent && window.parent !== window) {
    window.parent.postMessage(
      {
        source: "aitable-embed",
        type,
        payload,
      },
      "*",
    );
  }
}

export function getQuickAction(actionId) {
  return QUICK_ACTIONS.find((item) => item.id === actionId) || null;
}

export function buildPlanForAction(actionId, source = "quick-action") {
  const action = getQuickAction(actionId);
  if (!action) {
    return {
      kind: "error",
      source,
      title: "Unknown action",
      summary: `Action "${actionId}" is not registered in the playground.`,
    };
  }

  return {
    kind: "action",
    source,
    actionId,
    title: action.label,
    summary: action.summary,
    prompt: action.prompt,
    transactionHint: action.transactionHint,
  };
}

export function inferPlanFromPrompt(prompt) {
  const rawPrompt = prompt.trim();
  const normalized = rawPrompt.toLowerCase();

  if (!rawPrompt) {
    return {
      kind: "error",
      source: "natural-language",
      title: "Empty prompt",
      summary: "Type one prompt or choose one quick action first.",
      rawPrompt,
    };
  }

  const matchers = [
    { id: "add_row", checks: ["add row", "append row", "新增行", "插入行"] },
    { id: "batch_adjust", checks: ["batch", "批量", "adjust two", "update two"] },
    { id: "move_row", checks: ["move row", "移动行", "reorder row"] },
    { id: "move_column", checks: ["move column", "移动列", "reorder column"] },
    { id: "delete_column", checks: ["delete column", "remove column", "删除列"] },
    { id: "undo", checks: ["undo", "撤销"] },
    { id: "replay", checks: ["replay", "重放"] },
    { id: "conflict_demo", checks: ["conflict", "冲突", "stale"] },
  ];

  const hit = matchers.find((matcher) =>
    matcher.checks.some((keyword) => normalized.includes(keyword)),
  );

  if (!hit) {
    return {
      kind: "draft",
      source: "natural-language",
      title: "Plan could not be mapped",
      summary:
        "Current MVP uses a local parser. Try keywords such as add row, batch, move row, move column, delete column, undo, replay, or conflict.",
      rawPrompt,
    };
  }

  return {
    ...buildPlanForAction(hit.id, "natural-language"),
    rawPrompt,
  };
}

export function parseCommandPlan(text, currentVersion) {
  const rawText = text.trim();
  if (!rawText) {
    return {
      kind: "error",
      source: "command-json",
      title: "Empty JSON",
      summary: "Paste one JSON command or transaction payload first.",
      rawText,
    };
  }

  try {
    const payload = JSON.parse(rawText);

    if (typeof payload?.action === "string") {
      return {
        ...buildPlanForAction(payload.action, "command-json"),
        rawText,
        payload,
      };
    }

    if (Array.isArray(payload?.ops)) {
      return {
        kind: "transaction",
        source: "command-json",
        title: payload.title || "Custom Transaction",
        summary: `Execute ${payload.ops.length} operation(s) from pasted JSON.`,
        rawText,
        payload,
        transaction: {
          baseVersion: payload.baseVersion ?? currentVersion,
          ops: payload.ops,
        },
      };
    }

    return {
      kind: "draft",
      source: "command-json",
      title: "Unsupported JSON shape",
      summary: 'Use {"action":"add_row"} or {"ops":[...]} as the first MVP format.',
      rawText,
      payload,
    };
  } catch (error) {
    return {
      kind: "error",
      source: "command-json",
      title: "Invalid JSON",
      summary: error instanceof Error ? error.message : String(error),
      rawText,
    };
  }
}

export function buildLiveEmbedUrl({
  tableId,
  workspaceId,
  conversationId,
  mode,
  debugUserId,
  token,
  title,
  lang,
}) {
  const params = new URLSearchParams();
  params.set("embed", "1");
  params.set("tableId", tableId);
  if (workspaceId) {
    params.set("workspaceId", workspaceId);
  }
  if (conversationId) {
    params.set("conversationId", conversationId);
  }
  params.set("mode", mode);
  params.set("title", title);
  if (lang === "zh" || lang === "en") {
    params.set("lang", lang);
  }
  if (token) {
    params.set("token", token);
  } else if (debugUserId) {
    params.set("debugUserId", debugUserId);
  }
  return `/embed?${params.toString()}`;
}

export function buildPageUrl(nextPage) {
  const url = new URL(window.location.href);
  url.searchParams.set("page", nextPage);
  return `${url.pathname}?${url.searchParams.toString()}`;
}

export function buildExternalAgentHeaders(agentConfig) {
  const headers = {
    "Content-Type": "application/json",
  };

  if (agentConfig.authMode === "bearer" && agentConfig.authValue) {
    headers.Authorization = `Bearer ${agentConfig.authValue}`;
  }

  if (agentConfig.authMode === "api_key" && agentConfig.authValue) {
    headers["X-API-Key"] = agentConfig.authValue;
  }

  return headers;
}

export function buildExternalAgentRequestBody({
  agentConfig,
  prompt,
  tableId,
  currentVersion,
  previewSummary,
  previewWindow,
  agentContext,
}) {
  const tableContext = {
    tableId,
    currentVersion,
    previewSummary,
    previewWindow,
    agentContext,
  };

  if (agentConfig.requestStyle === "openai_tools") {
    return {
      input: prompt,
      tableContext,
      tools: [
        {
          type: "function",
          function: {
            name: "apply_table_transaction",
            description: "Return one transaction plan for the table engine playground.",
            parameters: {
              type: "object",
              properties: {
                title: { type: "string" },
                summary: { type: "string" },
                baseVersion: { type: "integer" },
                readSet: {
                  type: "array",
                  items: { type: "string" },
                },
                ops: {
                  type: "array",
                  items: { type: "object" },
                },
              },
              required: ["ops"],
            },
          },
        },
      ],
    };
  }

  return {
    prompt,
    tableContext,
    expectedResponse: {
      action: "add_row | batch_adjust | move_row | move_column | delete_column | undo | replay | conflict_demo",
      orTransaction: {
        title: "string",
        summary: "string",
        baseVersion: currentVersion,
        readSet: [],
        ops: [],
      },
    },
  };
}

export function extractPlanCandidateFromExternalResponse(payload) {
  if (!payload || typeof payload !== "object") {
    return null;
  }

  if (payload.plan && typeof payload.plan === "object") {
    return payload.plan;
  }

  if (typeof payload.action === "string" || Array.isArray(payload.ops)) {
    return payload;
  }

  if (payload.transaction && typeof payload.transaction === "object") {
    return payload.transaction;
  }

  const toolCalls =
    payload.tool_calls ||
    payload.toolCalls ||
    payload.choices?.[0]?.message?.tool_calls ||
    payload.output?.flatMap?.((item) => item?.content || []) ||
    [];

  if (Array.isArray(toolCalls)) {
    for (const call of toolCalls) {
      const args =
        call?.function?.arguments ||
        call?.arguments ||
        call?.input ||
        call?.json;
      if (!args) {
        continue;
      }
      try {
        const parsed = typeof args === "string" ? JSON.parse(args) : args;
        if (parsed && typeof parsed === "object") {
          return parsed;
        }
      } catch {
        continue;
      }
    }
  }

  return null;
}

export function normalizeExternalPlan(candidate, currentVersion) {
  if (!candidate || typeof candidate !== "object") {
    return null;
  }

  if (typeof candidate.action === "string") {
    return {
      ...buildPlanForAction(candidate.action, "external-agent"),
      title: candidate.title || buildPlanForAction(candidate.action, "external-agent").title,
      summary:
        candidate.summary || buildPlanForAction(candidate.action, "external-agent").summary,
      rawResponse: candidate,
    };
  }

  if (Array.isArray(candidate.ops)) {
    return {
      kind: "transaction",
      source: "external-agent",
      title: candidate.title || "External Agent Transaction",
      summary:
        candidate.summary ||
        `Execute ${candidate.ops.length} operation(s) returned by the external agent.`,
      rawResponse: candidate,
      transaction: {
        baseVersion: candidate.baseVersion ?? currentVersion,
        readSet: candidate.readSet || [],
        ops: candidate.ops,
      },
    };
  }

  return null;
}

export function buildHostedAgentChatHistory(conversation, context) {
  const contextLines = [
    "Current active table context:",
    `workspaceId: ${context?.workspaceId || "-"}`,
    `conversationId: ${context?.conversationId || "-"}`,
    `activeTableId: ${context?.tableId || "-"}`,
    `activeTableName: ${context?.tableName || "-"}`,
    `currentVersion: ${context?.currentVersion ?? "-"}`,
    `contextEpoch: ${context?.contextEpoch ?? 0}`,
    "Unless the user explicitly names another table, operate on this active table only.",
    "Older chat messages may belong to previous active tables.",
  ];
  const recentMessages = (conversation || []).slice(-24).map((message) => {
    const messageContext = [
      message.workspaceId ? `workspaceId=${message.workspaceId}` : "",
      message.tableId ? `tableId=${message.tableId}` : "",
      message.contextEpoch !== undefined ? `contextEpoch=${message.contextEpoch}` : "",
    ]
      .filter(Boolean)
      .join(", ");
    const content = [message.title, message.body].filter(Boolean).join("\n");
    return {
      role:
        message.role === "assistant"
          ? "assistant"
          : message.role === "system"
            ? "system"
            : "user",
      content: messageContext ? `[${messageContext}]\n${content}` : content,
    };
  });

  return [{ role: "system", content: contextLines.join("\n") }, ...recentMessages];
}

export function getPreviewImpactSummary(changeSummary = {}, changes = []) {
  const normalizedChanges = Array.isArray(changes) ? changes : [];
  const affectedRowIds = new Set(
    normalizedChanges
      .filter((change) => change?.rowId && ["cell", "cell_format", "row", "row_resize"].includes(change.type))
      .map((change) => change.rowId),
  );
  const reportedAffectedRows = Number(changeSummary?.affectedRowCount);
  const reportedMergeCount = Number(changeSummary?.mergeCount);
  return {
    cellCount: Number(changeSummary?.cellCount ?? normalizedChanges.filter((change) => ["cell", "cell_format"].includes(change?.type)).length),
    affectedRowCount: Number.isFinite(reportedAffectedRows)
      ? reportedAffectedRows
      : affectedRowIds.size,
    rowStructureCount: Number(changeSummary?.rowCount || 0),
    columnStructureCount: Number(changeSummary?.columnCount ?? normalizedChanges.filter((change) => ["column", "column_rename"].includes(change?.type)).length),
    mergeCount: Number.isFinite(reportedMergeCount)
      ? reportedMergeCount
      : normalizedChanges.filter((change) => change?.type === "merge").length,
  };
}

export function getPreviewChangeLabel(change, lang = "en") {
  const zh = lang === "zh";
  const labels = {
    cell: zh ? "更新单元格" : "Update cell",
    cell_format: zh ? "设置单元格格式" : "Format cell",
    column_rename: zh ? "重命名列" : "Rename column",
    row: zh ? "行结构变更" : "Row structure change",
    column: zh ? "列结构变更" : "Column structure change",
    row_resize: zh ? "调整行高" : "Resize row",
    column_resize: zh ? "调整列宽" : "Resize column",
    row_order: zh ? "调整行顺序" : "Reorder rows",
    column_order: zh ? "调整列顺序" : "Reorder columns",
    merge: change?.afterExists
      ? (zh ? "合并单元格" : "Merge cells")
      : (zh ? "取消合并" : "Unmerge cells"),
  };
  return labels[change?.type] || (zh ? "其他变更" : "Other change");
}

export function formatPreviewChange(change, lang = "en", labels = {}) {
  if (!change) {
    return lang === "zh" ? "无变更" : "No change";
  }

  const existing = lang === "zh" ? "已有" : "existing";
  const missing = lang === "zh" ? "无" : "missing";
  const arrow = " → ";

  const rowLabel = labels.rowLabel || change.rowId;
  const columnLabel = labels.columnLabel || change.columnKey;
  const address = labels.address ? ` (${labels.address})` : "";
  if (change.type === "cell") {
    return `${rowLabel} · ${columnLabel}${address}: ${change.before}${arrow}${change.after}`;
  }
  if (change.type === "cell_format") {
    return `${rowLabel} · ${columnLabel}${address}: ${JSON.stringify(change.before || {})}${arrow}${JSON.stringify(change.after || {})}`;
  }
  if (change.type === "column_rename") {
    return `${change.columnKey || change.columnId}: ${change.before}${arrow}${change.after}`;
  }

  if (change.type === "row") {
    return `${change.rowId}: ${change.beforeExists ? existing : missing}${arrow}${change.afterExists ? existing : missing}`;
  }

  if (change.type === "column") {
    return `${change.columnKey || change.columnId}: ${change.beforeExists ? existing : missing}${arrow}${change.afterExists ? existing : missing}`;
  }

  if (change.type === "row_resize") {
    return `${change.rowId}: ${change.before ?? (lang === "zh" ? "默认" : "default")}${arrow}${change.after ?? (lang === "zh" ? "默认" : "default")} px`;
  }

  if (change.type === "column_resize") {
    return `${change.columnKey || change.columnId}: ${change.before ?? (lang === "zh" ? "默认" : "default")}${arrow}${change.after ?? (lang === "zh" ? "默认" : "default")} px`;
  }

  if (change.type === "row_order") {
    return lang === "zh" ? "行顺序将调整" : "Row order will change";
  }

  if (change.type === "column_order") {
    return lang === "zh" ? "列顺序将调整" : "Column order will change";
  }

  if (change.type === "merge") {
    const merge = change.after || change.before || {};
    const rowCount = Array.isArray(merge.rowIds) ? merge.rowIds.length : 0;
    const columnCount = Array.isArray(merge.columnIds) ? merge.columnIds.length : 0;
    const region = rowCount && columnCount
      ? `${rowCount} × ${columnCount}`
      : (change.mergeId || (lang === "zh" ? "所选区域" : "selected region"));
    if (change.afterExists) {
      return lang === "zh" ? `合并 ${region} 区域，保留所有单元格值` : `Merge ${region} region and preserve all cell values`;
    }
    return lang === "zh" ? `取消合并 ${region} 区域，保留所有单元格值` : `Unmerge ${region} region and preserve all cell values`;
  }

  return lang === "zh" ? "其他变更" : change.type || "Unknown change";
}

export function buildActionTransactionPayload(actionId, context) {
  const { currentVersion, history, cellMap, table, orderedColumns } = context;

  switch (actionId) {
    case "add_row": {
      const seq = history.length + 1;
      const income = 800 + seq * 120;
      return {
        baseVersion: currentVersion,
        ops: [
          {
            op: "add_row",
            cells: {
              item: `New income #${seq}`,
              income,
              expense: 0,
              balance: income,
            },
          },
        ],
      };
    }
    case "batch_adjust":
      return {
        baseVersion: currentVersion,
        ops: [
          {
            op: "batch_update",
            updates: [
              {
                target: { by: "id", value: "row_002" },
                column_key: "expense",
                value: Number(cellMap.get("row_002")?.expense || 0) + 180,
              },
              {
                target: { by: "id", value: "row_003" },
                column_key: "item",
                value: "Food (batch adjusted)",
              },
            ],
          },
        ],
      };
    case "move_row":
      if (!table?.rows?.length || table.rows.length < 2) {
        throw new Error("At least two rows are required to move rows.");
      }
      return {
        baseVersion: currentVersion,
        ops: [
          {
            op: "move_row",
            target: { by: "id", value: table.rows[0].id },
            after: { by: "id", value: table.rows[table.rows.length - 1].id },
          },
        ],
      };
    case "move_column":
      if (!orderedColumns.length || orderedColumns.length < 2) {
        throw new Error("At least two columns are required to move columns.");
      }
      return {
        baseVersion: currentVersion,
        ops: [
          {
            op: "move_column",
            target: { by: "id", value: orderedColumns[0].id },
            after: { by: "id", value: orderedColumns[orderedColumns.length - 1].id },
          },
        ],
      };
    case "delete_column":
      if (!orderedColumns.length || orderedColumns.length < 2) {
        throw new Error("Keep at least one column. Delete is blocked.");
      }
      return {
        baseVersion: currentVersion,
        ops: [
          {
            op: "delete_column",
            target: { by: "id", value: orderedColumns[orderedColumns.length - 1].id },
          },
        ],
      };
    case "conflict_demo":
      if (currentVersion <= 1) {
        throw new Error("Run one successful transaction first, then create one stale-version conflict.");
      }
      return {
        baseVersion: currentVersion - 1,
        ops: [
          {
            op: "update_cell",
            target: { by: "id", value: "row_001" },
            column_key: "income",
            value: Number(cellMap.get("row_001")?.income || 0) + 1,
          },
        ],
      };
    default:
      return null;
  }
}
