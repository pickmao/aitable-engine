import { isEnvelopeSuccess, readEnvelope } from "./appRuntime.js";

// Only overlap reads when the requested workspace is known. The resolved
// workspace remains authoritative (including when the server normalizes it).
export async function loadInitialWorkspace(options, { getContext, listTables }) {
  const [contextJson, requestedTablesJson] = await Promise.all([
    getContext(options),
    options.workspaceId ? listTables("", 30, { workspaceId: options.workspaceId }) : null,
  ]);
  const contextEnvelope = readEnvelope(contextJson);
  if (!isEnvelopeSuccess(contextEnvelope)) {
    throw new Error(contextEnvelope.message || "Failed to resolve your workspace.");
  }
  const context = contextEnvelope.data || {};
  const workspaceId = context.workspaceId || options.workspaceId;
  const tablesEnvelope = readEnvelope(
    requestedTablesJson && workspaceId === options.workspaceId
      ? requestedTablesJson
      : await listTables("", 30, { workspaceId }),
  );
  if (!isEnvelopeSuccess(tablesEnvelope)) {
    throw new Error(tablesEnvelope.message || "Failed to load your tables.");
  }
  return { context, tablesEnvelope };
}

// A successful switch already contains an authorized table snapshot. Reuse
// that response for this load only; older servers may return just an event.
export async function loadTableEnvelope(tableId, response, getTable) {
  if (response) {
    const envelope = readEnvelope(await response);
    if (!isEnvelopeSuccess(envelope)) return envelope;
    if (envelope.data?.table && envelope.data.tableId === tableId) return envelope;
  }
  return readEnvelope(await getTable(tableId));
}
