const EMPTY_INPUT_SCHEMA = {
  type: "object",
  properties: {},
  additionalProperties: false,
};

const MAX_PREVIEW_OPERATIONS = 100;

function assertObjectInput(input) {
  if (input === undefined) {
    return {};
  }
  if (!input || typeof input !== "object" || Array.isArray(input)) {
    throw new TypeError("Tool input must be an object.");
  }
  return input;
}

function assertAllowedFields(input, allowedFields) {
  for (const field of Object.keys(input)) {
    if (!allowedFields.includes(field)) {
      throw new TypeError(`Unexpected input field: ${field}`);
    }
  }
}

function readRequiredString(input, field, maxLength) {
  const value = typeof input[field] === "string" ? input[field].trim() : "";
  if (!value) {
    throw new TypeError(`${field} is required.`);
  }
  if (value.length > maxLength) {
    throw new TypeError(`${field} must be at most ${maxLength} characters.`);
  }
  return value;
}

function readBoundedInteger(input, field, fallback, minimum, maximum) {
  if (input[field] === undefined) {
    return fallback;
  }
  const value = input[field];
  if (!Number.isInteger(value) || value < minimum || value > maximum) {
    throw new TypeError(`${field} must be an integer between ${minimum} and ${maximum}.`);
  }
  return value;
}

function normalizeReadInput(rawInput) {
  const input = assertObjectInput(rawInput);
  assertAllowedFields(input, ["offset", "limit"]);
  return {
    offset: readBoundedInteger(input, "offset", 0, 0, 1_000_000),
    limit: readBoundedInteger(input, "limit", 50, 1, 200),
  };
}

function normalizeEmptyInput(rawInput) {
  const input = assertObjectInput(rawInput);
  assertAllowedFields(input, []);
  return {};
}

function normalizeTableSelectionInput(rawInput) {
  const input = assertObjectInput(rawInput);
  assertAllowedFields(input, ["tableId"]);
  return { tableId: readRequiredString(input, "tableId", 256) };
}

function normalizeStageInput(rawInput) {
  const input = assertObjectInput(rawInput);
  assertAllowedFields(input, ["instruction"]);
  return { instruction: readRequiredString(input, "instruction", 4_000) };
}

function normalizeConfirmationInput(rawInput) {
  const input = assertObjectInput(rawInput);
  assertAllowedFields(input, ["confirmationId"]);
  return { confirmationId: readRequiredString(input, "confirmationId", 256) };
}

function normalizePreviewOperationInput(rawInput) {
  const input = assertObjectInput(rawInput);
  assertAllowedFields(input, ["operationId"]);
  return { operationId: readRequiredString(input, "operationId", 256) };
}

function createPreviewOperationId() {
  const randomPart = Math.random().toString(36).slice(2, 12);
  return `webmcp_preview_${Date.now().toString(36)}_${randomPart}`;
}

function serializeOperationError(error) {
  return {
    type: error?.name || "Error",
    message: error instanceof Error ? error.message : String(error || "Unknown error"),
  };
}

function getActiveBridge(getBridge) {
  const bridge = getBridge();
  if (!bridge) {
    throw new Error("AITable is not ready for WebMCP requests.");
  }
  return bridge;
}

export function createAITableWebMcpToolDefinitions(getBridge) {
  if (typeof getBridge !== "function") {
    throw new TypeError("getBridge must be a function.");
  }

  const previewOperations = new Map();

  function prunePreviewOperations() {
    while (previewOperations.size >= MAX_PREVIEW_OPERATIONS) {
      const completedOperation = [...previewOperations].find(
        ([, operation]) => operation.status !== "generating",
      );
      if (!completedOperation) {
        break;
      }
      previewOperations.delete(completedOperation[0]);
    }
  }

  function storePreviewOperationResult(operationId, result) {
    const status = result?.status || "pending_confirmation";
    previewOperations.set(operationId, {
      status,
      result: { ...result, status },
    });
  }

  function updatePreviewOperationByConfirmation(confirmationId, result) {
    for (const [operationId, operation] of previewOperations) {
      if (operation.result?.confirmationId === confirmationId) {
        storePreviewOperationResult(operationId, result);
        return;
      }
    }
  }

  return [
    {
      name: "read_active_table",
      title: "Read active table",
      description:
        "Read a bounded page of rows and column metadata from the active AITable table without changing data.",
      inputSchema: {
        type: "object",
        properties: {
          offset: { type: "integer", minimum: 0, maximum: 1_000_000, default: 0 },
          limit: { type: "integer", minimum: 1, maximum: 200, default: 50 },
        },
        additionalProperties: false,
      },
      annotations: { readOnlyHint: true, untrustedContentHint: true },
      execute(rawInput) {
        return getActiveBridge(getBridge).readActiveTable(normalizeReadInput(rawInput));
      },
    },
    {
      name: "list_available_tables",
      title: "List available tables",
      description:
        "List tables available in the current AITable workspace and identify the active table without changing state.",
      inputSchema: EMPTY_INPUT_SCHEMA,
      annotations: { readOnlyHint: true, untrustedContentHint: true },
      execute(rawInput) {
        normalizeEmptyInput(rawInput);
        return getActiveBridge(getBridge).listAvailableTables();
      },
    },
    {
      name: "select_active_table",
      title: "Select active table",
      description:
        "Navigate the visible AITable workspace to one table returned by list_available_tables. This does not edit table data.",
      inputSchema: {
        type: "object",
        properties: { tableId: { type: "string", minLength: 1, maxLength: 256 } },
        required: ["tableId"],
        additionalProperties: false,
      },
      annotations: { readOnlyHint: false, untrustedContentHint: true },
      execute(rawInput) {
        return getActiveBridge(getBridge).selectActiveTable(normalizeTableSelectionInput(rawInput));
      },
    },
    {
      name: "start_table_change_preview",
      title: "Start table change preview",
      description:
        "Start generating a visible, reviewable AITable change preview and immediately return an operationId. Poll get_table_change_preview_status until it returns pending_confirmation or failed. This never commits data.",
      inputSchema: {
        type: "object",
        properties: { instruction: { type: "string", minLength: 1, maxLength: 4_000 } },
        required: ["instruction"],
        additionalProperties: false,
      },
      annotations: { readOnlyHint: false, untrustedContentHint: true },
      execute(rawInput) {
        const input = normalizeStageInput(rawInput);
        const bridge = getActiveBridge(getBridge);
        if ([...previewOperations.values()].some((operation) => operation.status === "generating")) {
          throw new Error("A table change preview is already generating.");
        }
        prunePreviewOperations();
        const operationId = createPreviewOperationId();
        previewOperations.set(operationId, { status: "generating" });
        void Promise.resolve()
          .then(() => bridge.stageTableChanges(input))
          .then((result) => storePreviewOperationResult(operationId, result))
          .catch((error) => {
            previewOperations.set(operationId, {
              status: "failed",
              error: serializeOperationError(error),
            });
          });
        return { status: "generating", operationId, pollAfterMs: 500 };
      },
    },
    {
      name: "get_table_change_preview_status",
      title: "Get table change preview status",
      description:
        "Read the status of a preview operation returned by start_table_change_preview. When ready, this returns the confirmationId required by commit_staged_changes or cancel_staged_changes.",
      inputSchema: {
        type: "object",
        properties: { operationId: { type: "string", minLength: 1, maxLength: 256 } },
        required: ["operationId"],
        additionalProperties: false,
      },
      annotations: { readOnlyHint: true, untrustedContentHint: true },
      execute(rawInput) {
        const { operationId } = normalizePreviewOperationInput(rawInput);
        const operation = previewOperations.get(operationId);
        if (!operation) {
          throw new Error(`Unknown preview operation: ${operationId}`);
        }
        if (operation.status === "generating") {
          return { operationId, status: "generating", pollAfterMs: 500 };
        }
        if (operation.status === "failed") {
          return { operationId, status: "failed", error: operation.error };
        }
        return { operationId, ...operation.result };
      },
    },
    {
      name: "commit_staged_changes",
      title: "Commit staged changes",
      description:
        "Commit the currently visible staged AITable change after explicit confirmation. The confirmationId must match the active preview.",
      inputSchema: {
        type: "object",
        properties: { confirmationId: { type: "string", minLength: 1, maxLength: 256 } },
        required: ["confirmationId"],
        additionalProperties: false,
      },
      annotations: { readOnlyHint: false, untrustedContentHint: true },
      execute(rawInput) {
        const input = normalizeConfirmationInput(rawInput);
        const bridge = getActiveBridge(getBridge);
        return Promise.resolve(bridge.commitStagedChanges(input)).then((result) => {
          updatePreviewOperationByConfirmation(input.confirmationId, result);
          return result;
        });
      },
    },
    {
      name: "cancel_staged_changes",
      title: "Cancel staged changes",
      description:
        "Cancel the currently visible staged AITable change without editing table data. The confirmationId must match the active preview.",
      inputSchema: {
        type: "object",
        properties: { confirmationId: { type: "string", minLength: 1, maxLength: 256 } },
        required: ["confirmationId"],
        additionalProperties: false,
      },
      annotations: { readOnlyHint: false, untrustedContentHint: true },
      execute(rawInput) {
        const input = normalizeConfirmationInput(rawInput);
        const bridge = getActiveBridge(getBridge);
        return Promise.resolve(bridge.cancelStagedChanges(input)).then((result) => {
          updatePreviewOperationByConfirmation(input.confirmationId, result);
          return result;
        });
      },
    },
  ];
}

export function registerAITableWebMcpTools({
  documentObject = typeof document === "undefined" ? undefined : document,
  getBridge,
  onError = (error) => console.warn("AITable WebMCP registration failed", error),
} = {}) {
  const context = documentObject?.modelContext;
  if (!context?.registerTool) {
    return () => {};
  }

  const lifecycle = new AbortController();
  const tools = createAITableWebMcpToolDefinitions(getBridge);
  const reportRegistrationError = (error) => {
    if (lifecycle.signal.aborted && error?.name === "AbortError") {
      return;
    }
    onError(error);
  };

  for (const tool of tools) {
    try {
      void Promise.resolve(
        context.registerTool(tool, { signal: lifecycle.signal }),
      ).catch(reportRegistrationError);
    } catch (error) {
      reportRegistrationError(error);
    }
  }

  return () => lifecycle.abort();
}
