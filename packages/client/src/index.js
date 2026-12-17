import { AITableError } from './errors.js';
import { createHttp, queryString, requireString, resource } from './http.js';
export { AITableError } from './errors.js';
export { createHttpAgentTransport } from './transport.js';

const writeOptions = (options) => {
  requireString(options?.idempotencyKey, 'idempotencyKey');
  return options;
};

export function createClient(options) {
  const http = createHttp(options);
  const tablePath = id => `/tables/${resource(id, 'tableId')}`;
  const proposalPath = id => `/change-sets/${resource(id, 'changeSetId')}`;
  const client = {
    async getCapabilities(requestOptions) {
      const result = await http.request('/capabilities', requestOptions);
      if (result?.protocolVersion !== undefined && !/^1(?:\.|$)/.test(String(result.protocolVersion))) throw new AITableError({ code: 'incompatible_protocol', message: `This SDK requires integration protocol 1; the service reports ${result.protocolVersion}`, retryable: false });
      return result;
    },
    getTable: (tableId, requestOptions) => http.request(tablePath(tableId), requestOptions),
    getTableSnapshot: (tableId, requestOptions) => http.request(`${tablePath(tableId)}/snapshot`, requestOptions),
    listTables: (params, requestOptions) => http.request(`/tables${queryString(params)}`, requestOptions),
    createTable: (input, requestOptions) => http.request('/tables', { ...requestOptions, method: 'POST', body: input }),
    queryTable: (tableId, input, requestOptions) => http.request(`${tablePath(tableId)}/query`, { ...requestOptions, method: 'POST', body: input }),
    aggregateTable: (tableId, input, requestOptions) => http.request(`${tablePath(tableId)}/aggregate`, { ...requestOptions, method: 'POST', body: input }),
    createChangeSet: (tableId, input, requestOptions) => http.request(`${tablePath(tableId)}/change-sets`, { ...writeOptions(requestOptions), method: 'POST', body: input }),
    getChangeSet: (changeSetId, requestOptions) => http.request(proposalPath(changeSetId), requestOptions),
    getChangeSetDiff: (changeSetId, params, requestOptions) => http.request(`${proposalPath(changeSetId)}/diff${queryString(params)}`, requestOptions),
    reviewChangeSet: (changeSetId, input, requestOptions) => http.request(`${proposalPath(changeSetId)}/review`, { ...requestOptions, method: 'POST', body: input }),
    commitChangeSet: (changeSetId, input, requestOptions) => http.request(`${proposalPath(changeSetId)}/commit`, { ...writeOptions(requestOptions), method: 'POST', body: input }),
    cancelChangeSet: (changeSetId, requestOptions) => http.request(`${proposalPath(changeSetId)}/cancel`, { ...requestOptions, method: 'POST', body: {} }),
    createUndoProposal: (tableId, input, requestOptions) => http.request(`${tablePath(tableId)}/undo-proposals`, { ...writeOptions(requestOptions), method: 'POST', body: input }),
    createRedoProposal: (tableId, input, requestOptions) => http.request(`${tablePath(tableId)}/redo-proposals`, { ...writeOptions(requestOptions), method: 'POST', body: input }),
    previewExcel: (input, requestOptions) => http.request('/excel/preview', { ...requestOptions, method: 'POST', body: input }),
    exportTableXlsx: (tableId, input, requestOptions) => http.request(`${tablePath(tableId)}/export-xlsx`, { ...requestOptions, method: 'POST', body: input }),
    getHistory: (tableId, params, requestOptions) => http.request(`${tablePath(tableId)}/history${queryString(params)}`, requestOptions),
    async getTableVersion(tableId, requestOptions) {
      const table = await client.getTable(tableId, requestOptions);
      if (!Number.isSafeInteger(table?.version) || table.version < 0) throw new AITableError({ code: 'invalid_response', message: 'The table response is missing a valid version', retryable: false });
      return table.version;
    },
    subscribeTableEvents(tableId, { onEvent, onError, signal, initialVersion, pollIntervalMs = 2000 } = {}) {
      requireString(tableId, 'tableId');
      if (typeof onEvent !== 'function' || !Number.isFinite(pollIntervalMs) || pollIntervalMs < 10) throw new AITableError({ code: 'invalid_argument', message: 'Provide onEvent and pollIntervalMs of at least 10ms', retryable: false });
      const controller = new AbortController();
      let disposed = false;
      let timer;
      let previousVersion = initialVersion;
      const stop = () => { if (disposed) return; disposed = true; clearTimeout(timer); controller.abort(); signal?.removeEventListener('abort', stop); };
      signal?.addEventListener('abort', stop, { once: true });
      if (signal?.aborted) stop();
      async function poll() {
        if (disposed) return;
        try {
          const version = await client.getTableVersion(tableId, { signal: controller.signal });
          if (!disposed && previousVersion !== undefined && version !== previousVersion) onEvent({ type: 'version_changed', tableId, version, previousVersion });
          previousVersion = version;
        } catch (error) {
          if (disposed) return;
          try { onError?.(error); } finally { if (!error.retryable) stop(); }
        }
        if (!disposed) { timer = setTimeout(poll, pollIntervalMs); timer.unref?.(); }
      }
      void poll();
      return stop;
    },
  };
  return Object.freeze(client);
}
