import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { AITableError } from '@aitable/client';
import { GridWorkbench } from './GridWorkbench.js';
import TableNavigation from './TableNavigation.js';
import { ExcelDialog } from './ExcelDialog.js';
import { parseValue } from './values.js';
import { AgentPanel } from './AgentPanel.js';
import { CreateTableDialog } from './CreateTableDialog.js';
import { WorkbenchIcon } from './workbench/index.js';
export { AgentPanel };

const h = React.createElement;
const clientIdentities = new WeakMap();
let nextClientIdentity = 0;
const clientIdentity = (client) => { if (!clientIdentities.has(client)) clientIdentities.set(client, ++nextClientIdentity); return clientIdentities.get(client); };
const EMPTY_SELECTION = { rowIds: [], columnKeys: [] };
const text = {
  en: { loading: 'Loading…', empty: 'This table has no rows.', refresh: 'Refresh', history: 'History', edit: 'Edit cell', save: 'Preview change', cancel: 'Cancel', clear: 'Set to null', next: 'Next page', previous: 'Previous page', readOnly: 'Read only', saved: 'Saved to your service', ready: 'Ready', pending: 'Pending confirmation', changed: 'The table changed. Refresh or recreate your proposal if there is a conflict.', retry: 'Retry', version: 'Version', proposal: 'Change preview', before: 'Before', after: 'After', row: 'Row', column: 'Column', confirm: 'Approve and save', more: 'Load more', noChanges: 'No cell changes.', committed: 'Already committed', conflict: 'Conflict. Refresh and create a new proposal.', undo: 'Preview undo', close: 'Close', agent: 'Your Agent', message: 'Message', send: 'Send', recover: 'Recover run', running: 'Agent is running', completed: 'Agent finished. Proposals still need confirmation.', cancelled: 'Agent cancelled', review: 'Review proposal', null: 'null', editHelp: 'Use arrow keys to move. Enter or F2 edits a cell; Escape cancels editing.', unavailable: 'Unavailable', disconnected: 'Connection interrupted. Retry or recover the run.', awaiting: 'Review all pages of changes before confirming.', invalid: 'Enter a valid value for this column.', previewFailed: 'Could not create the proposal. Retry uses the same request.', readError: 'Could not load this table.', approval: 'Approval or commit permission is required.', clearHelp: 'Empty text and null are different values.', noHistory: 'No transactions yet.', noAgent: 'No Agent transport configured.' },
  zh: { loading: '加载中…', empty: '表格暂无数据。', refresh: '刷新', history: '历史', edit: '编辑单元格', save: '预览修改', cancel: '取消', clear: '设为空值', next: '下一页', previous: '上一页', readOnly: '只读', saved: '已保存至客户服务', ready: '就绪', pending: '等待确认', changed: '表格已有新版本。发生冲突时请刷新并重新创建提案。', retry: '重试', version: '版本', proposal: '变更预览', before: '修改前', after: '修改后', row: '行', column: '列', confirm: '确认并保存', more: '加载更多', noChanges: '没有单元格变化。', committed: '已提交', conflict: '版本冲突，请刷新后重新创建提案。', undo: '预览撤销', close: '关闭', agent: '客户 Agent', message: '消息', send: '发送', recover: '恢复运行状态', running: 'Agent 正在运行', completed: 'Agent 已完成，提案仍需确认。', cancelled: 'Agent 已取消', review: '查看提案', null: '空值', editHelp: '方向键移动选区；Enter 或 F2 编辑；Escape 取消编辑。', unavailable: '不可用', disconnected: '连接中断，可重试或恢复运行状态。', awaiting: '请查看全部差异分页后确认。', invalid: '请输入符合列类型的值。', previewFailed: '创建提案失败，重试将使用原请求。', readError: '无法加载表格。', approval: '需要审批与提交权限。', clearHelp: '空字符串与空值是不同的值。', noHistory: '暂无事务记录。', noAgent: '未配置 Agent 接口。' },
};
const labels = (locale) => text[String(locale || 'zh-CN').startsWith('zh') ? 'zh' : 'en'];
const idempotencyKey = () => globalThis.crypto?.randomUUID?.() || `aitable-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
const isAbort = (error) => error?.name === 'AbortError';
const asError = (error, fallback) => error instanceof AITableError ? error : new AITableError({ code: error?.code || 'CLIENT_ERROR', message: error?.message || fallback || 'AITable request failed', retryable: error?.retryable ?? true, requestId: error?.requestId, status: error?.status, details: error?.details, cause: error });
const isConflict = (error) => ['VERSION_CONFLICT', 'LEASE_CONFLICT', 'IDEMPOTENCY_CONFLICT', 'PROPOSAL_CHANGED', 'CURSOR_EXPIRED', 'SNAPSHOT_EXPIRED', 'CONFLICT'].includes(String(error?.code).toUpperCase());
const isAccessFailure = (error) => ['UNAUTHENTICATED', 'FORBIDDEN'].includes(String(error?.code).toUpperCase());
const permitted = (capabilities, key) => capabilities?.[key] === true;
const useLatest = (value) => { const ref = useRef(value); ref.current = value; return ref; };
const displayValue = (value, l) => value === null || value === undefined ? l.null : typeof value === 'object' ? JSON.stringify(value) : String(value);
const cellKey = (rowId, columnKey) => JSON.stringify([rowId, columnKey]);
const errorView = (error) => error && h('p', { className: 'aitable-error', role: 'alert' }, `${error.code}: ${error.message}`);
const button = (label, onClick, extra = {}) => h('button', { type: 'button', onClick, ...extra }, label);

function verifyProposal(proposal, tableId) {
  if (!proposal?.changeSetId || (tableId && proposal.tableId !== tableId) || !Number.isInteger(proposal.revision) || !proposal.contentDigest) {
    throw Object.assign(new Error('The service returned an invalid or unrelated proposal'), { code: 'PROTOCOL_ERROR', retryable: false, requestId: '' });
  }
  return { ...proposal };
}

function verifyRun(run, runId) {
  if (run?.runId !== runId || !['queued', 'running', 'completed', 'cancelled', 'failed'].includes(run.status) || !Array.isArray(run.changeSetIds) || run.changeSetIds.some((id) => typeof id !== 'string')) throw Object.assign(new Error('The Agent returned an invalid or unrelated run'), { code: 'PROTOCOL_ERROR', retryable: false });
  return run;
}

/** Server-derived diff and revision-bound explicit approval. Never trusts Agent text. */
export function ChangeSetPreview({ client, changeSetId, tableId, locale, canCommit = true, onCommitted, onCancelled, onConflict, onError }) {
  const l = labels(locale);
  const callbacks = useLatest({ onCommitted, onCancelled, onConflict, onError });
  const [state, setState] = useState({ loading: true, proposal: null, items: [], nextCursor: null, total: 0, error: null, busy: false });
  const [retryLoad, setRetryLoad] = useState(0);
  const scope = useRef(null);
  const closeRef = useRef(null);
  useEffect(() => {
    const controller = new AbortController();
    const current = { controller, client, changeSetId, commitKey: idempotencyKey(), reviewed: false, notified: false };
    scope.current = current;
    setState({ loading: true, proposal: null, items: [], nextCursor: null, total: 0, error: null, busy: false });
    (async () => {
      try {
        const proposal = verifyProposal(await client.getChangeSet(changeSetId, { signal: controller.signal }), tableId);
        const diff = await client.getChangeSetDiff(changeSetId, { pageSize: 100 }, { signal: controller.signal });
        if (!controller.signal.aborted) setState({ loading: false, proposal, items: diff.items, nextCursor: diff.nextCursor, total: diff.total, error: null, busy: false });
      } catch (raw) {
        if (controller.signal.aborted || isAbort(raw)) return;
        const error = asError(raw);
        setState((s) => ({ ...s, loading: false, error }));
        callbacks.current.onError?.(error);
      }
    })();
    closeRef.current?.focus();
    return () => { controller.abort(); if (scope.current === current) scope.current = null; };
  }, [client, changeSetId, tableId, retryLoad]);

  const report = (raw, current) => {
    if (scope.current !== current || current.controller.signal.aborted || isAbort(raw)) return;
    const error = asError(raw);
    setState((s) => ({ ...s, busy: false, error }));
    if (isConflict(error)) callbacks.current.onConflict?.(error);
    callbacks.current.onError?.(error);
  };
  const loadMore = async () => {
    const current = scope.current;
    if (!current || state.busy || !state.nextCursor) return;
    setState((s) => ({ ...s, busy: true, error: null }));
    try {
      const diff = await client.getChangeSetDiff(changeSetId, { pageSize: 100, cursor: state.nextCursor }, { signal: current.controller.signal });
      if (scope.current === current) setState((s) => ({ ...s, busy: false, items: [...s.items, ...diff.items], nextCursor: diff.nextCursor, total: diff.total }));
    } catch (error) { report(error, current); }
  };
  const commit = async () => {
    const current = scope.current;
    if (!current || state.busy || !state.proposal || state.nextCursor || !canCommit || current.notified || isConflict(state.error)) return;
    setState((s) => ({ ...s, busy: true, error: null }));
    const bound = { revision: state.proposal.revision, contentDigest: state.proposal.contentDigest };
    try {
      if (!current.reviewed) {
        await client.reviewChangeSet(changeSetId, { decision: 'approve', ...bound }, { signal: current.controller.signal });
        current.reviewed = true;
      }
      const receipt = await client.commitChangeSet(changeSetId, bound, { idempotencyKey: current.commitKey, signal: current.controller.signal });
      if (scope.current !== current || current.controller.signal.aborted) return;
      if (receipt?.tableId !== state.proposal.tableId || receipt?.changeSetId !== changeSetId || !receipt.transactionId || !Number.isInteger(receipt.version) || !receipt.committedAt) throw Object.assign(new Error('The service did not return a commit receipt'), { code: 'PROTOCOL_ERROR' });
      current.notified = true;
      setState((s) => ({ ...s, busy: false, proposal: { ...s.proposal, status: 'committed' } }));
      callbacks.current.onCommitted?.(receipt);
    } catch (error) { report(error, current); }
  };
  const cancel = async () => {
    const current = scope.current;
    if (!current || state.busy) return;
    if (state.proposal?.status === 'committed') { callbacks.current.onCancelled?.(); return; }
    setState((s) => ({ ...s, busy: true, error: null }));
    try {
      await client.cancelChangeSet(changeSetId, { signal: current.controller.signal });
      if (scope.current === current) callbacks.current.onCancelled?.();
    } catch (error) { report(error, current); }
  };
  const inactive = ['committed', 'cancelled', 'rejected', 'failed'].includes(state.proposal?.status);
  return h('section', { className: 'aitable-preview aitable-surface', role: 'region', 'aria-label': l.proposal, 'aria-busy': state.loading || state.busy },
    h('div', { className: 'aitable-panel-heading' }, h('h3', null, l.proposal), button(state.proposal?.status === 'committed' ? l.close : l.cancel, cancel, { ref: closeRef, disabled: state.busy })),
    state.loading ? h('p', { role: 'status' }, l.loading) : null,
    errorView(state.error),
    !state.loading && !state.proposal && state.error && button(l.retry, () => setRetryLoad((n) => n + 1)),
    state.proposal && h('p', null, `${l.version} ${state.proposal.baseVersion} · ${changeSetId} · ${state.items.length}/${state.total}`),
    state.items.length > 0 && h('div', { className: 'aitable-diff-scroll' }, h('table', { className: 'aitable-diff' },
      h('thead', null, h('tr', null, ...[String(locale || 'zh').startsWith('zh') ? '操作类型' : 'Operation', l.row, l.column, l.before, l.after].map((label) => h('th', { key: label, scope: 'col' }, label)))),
      h('tbody', null, ...state.items.map((item, i) => h('tr', { key: `${item.rowId}:${item.columnKey}:${i}` }, h('td', null, item.kind || 'setCell'), h('td', null, item.rowId || '—'), h('td', null, item.columnKey || item.columnId || '—'), h('td', null, displayValue(item.before, l)), h('td', null, displayValue(item.after, l))))))),
    !state.loading && !state.items.length && !state.nextCursor && h('p', null, l.noChanges),
    state.nextCursor && h(React.Fragment, null, h('p', null, l.awaiting), button(l.more, loadMore, { disabled: state.busy })),
    state.proposal?.status === 'committed' && h('p', { role: 'status' }, l.committed),
    isConflict(state.error) && h('p', null, l.conflict),
    !canCommit && h('p', null, l.approval),
    !state.loading && !inactive && button(state.busy ? l.loading : l.confirm, commit, { className: 'aitable-primary', disabled: state.busy || !state.proposal || !!state.nextCursor || !canCommit || isConflict(state.error) }),
  );
}

export function HistoryPanel({ client, tableId, version, locale, canUndo = false, onProposalCreated, onError }) {
  const l = labels(locale);
  const callbacks = useLatest({ onProposalCreated, onError });
  const [state, setState] = useState({ loading: true, items: [], nextCursor: null, error: null, busy: false });
  const scope = useRef(null);
  useEffect(() => {
    const current = { controller: new AbortController(), keys: new Map() };
    scope.current = current;
    setState({ loading: true, items: [], nextCursor: null, error: null, busy: false });
    client.getHistory(tableId, { pageSize: 50 }, { signal: current.controller.signal }).then((result) => {
      if (scope.current === current) setState({ loading: false, items: result.items, nextCursor: result.nextCursor, error: null, busy: false });
    }).catch((raw) => {
      if (scope.current !== current || isAbort(raw)) return;
      const error = asError(raw); setState((s) => ({ ...s, loading: false, error })); callbacks.current.onError?.(error);
    });
    return () => { current.controller.abort(); if (scope.current === current) scope.current = null; };
  }, [client, tableId, version]);
  const act = async (transactionId) => {
    const current = scope.current;
    if (!current || state.busy) return;
    setState((s) => ({ ...s, busy: true, error: null }));
    try {
      if (transactionId) {
        if (!canUndo) return;
        if (!current.keys.has(transactionId)) current.keys.set(transactionId, idempotencyKey());
        const proposal = verifyProposal(await client.createUndoProposal(tableId, { transactionId, baseVersion: version }, { idempotencyKey: current.keys.get(transactionId), signal: current.controller.signal }), tableId);
        if (scope.current === current) callbacks.current.onProposalCreated?.({ changeSetId: proposal.changeSetId });
      } else {
        const result = await client.getHistory(tableId, { pageSize: 50, cursor: state.nextCursor }, { signal: current.controller.signal });
        if (scope.current === current) setState((s) => ({ ...s, items: [...s.items, ...result.items], nextCursor: result.nextCursor }));
      }
      if (scope.current === current) setState((s) => ({ ...s, busy: false }));
    } catch (raw) {
      if (scope.current !== current || isAbort(raw)) return;
      const error = asError(raw); setState((s) => ({ ...s, busy: false, error })); callbacks.current.onError?.(error);
    }
  };
  return h('section', { className: 'aitable-history aitable-surface', 'aria-label': l.history, 'aria-busy': state.loading || state.busy },
    h('h3', null, l.history), errorView(state.error), state.loading && h('p', { role: 'status' }, l.loading),
    !state.loading && !state.items.length && h('p', null, l.noHistory),
    h('ol', null, ...state.items.map((item) => h('li', { key: item.transactionId },
      h('span', null, `${l.version} ${item.version} · ${item.summary || item.transactionId} · ${item.committedAt || ''}`),
      canUndo && button(l.undo, () => act(item.transactionId), { disabled: state.busy })))),
    state.nextCursor && button(l.more, () => act(), { disabled: state.busy }),
  );
}

function AITableView({ client, tableId, mode = 'edit', height = 640, locale = 'zh-CN', theme, features = {}, agent, onReady, onSelectionChange, onProposalCreated, onCommitted, onConflict, onError, onToggleNavigation, onTableChange, onTableCreated, workspaceName, tabs = [], onCloseTab, onSelectTable, onTableInfo, compactAgent = false }) {
  const l = labels(locale);
  const callbacks = useLatest({ onReady, onSelectionChange, onProposalCreated, onCommitted, onConflict, onError });
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [page, setPage] = useState({ cursor: undefined, snapshotVersion: undefined, previous: [] });
  const [refresh, setRefresh] = useState(0);
  const [selection, setSelection] = useState(EMPTY_SELECTION);
  const [editing, setEditing] = useState(null);
  const [pendingRequest, setPendingRequest] = useState(null);
  const [busy, setBusy] = useState(false);
  const [proposal, setProposal] = useState(null);
  const [showHistory, setShowHistory] = useState(false);
  const [status, setStatus] = useState('ready');
  const [observedVersion, setObservedVersion] = useState(0);
  const [showAgent, setShowAgent] = useState(true);
  const [excelOpen, setExcelOpen] = useState(false);
  useEffect(() => { if (compactAgent) setShowAgent(false); }, [compactAgent]);
  const scope = useRef(null);
  const loadCounter = useRef(0);
  const scopeVersion = useRef(0);
  useEffect(() => {
    const current = { client, tableId, controller: new AbortController(), version: ++scopeVersion.current, ready: false, snapshotVersion: 0 };
    scope.current = current;
    setData(null); setError(null); setSelection(EMPTY_SELECTION); setEditing(null); setPendingRequest(null); setBusy(false); setProposal(null); setShowHistory(false); setStatus('ready'); setObservedVersion(0);
    setPage({ cursor: undefined, snapshotVersion: undefined, previous: [] });
    return () => { current.controller.abort(); if (scope.current === current) scope.current = null; };
  }, [client, tableId]);
  useEffect(() => {
    const current = scope.current;
    if (!current || current.client !== client || current.tableId !== tableId) return;
    const controller = new AbortController();
    const number = ++loadCounter.current;
    const active = () => scope.current === current && !controller.signal.aborted && number === loadCounter.current;
    setLoading(true); setError(null);
    (async () => {
      try {
        const [capabilities, table] = await Promise.all([
          client.getCapabilities({ signal: controller.signal }),
          client.getTable(tableId, { signal: controller.signal }),
        ]);
        if (!active()) return;
        if (table.tableId !== tableId) throw Object.assign(new Error('The service returned a different table'), { code: 'PROTOCOL_ERROR' });
        const full = capabilities.features?.snapshot === true && typeof client.getTableSnapshot === 'function'
          ? await client.getTableSnapshot(tableId, { signal: controller.signal }) : null;
        if (full && (full.tableId !== tableId || !full.table || !Array.isArray(full.table.rows) || !Array.isArray(full.table.columns) || !Number.isInteger(full.snapshotVersion))) throw Object.assign(new Error('The service returned an invalid snapshot'), { code: 'PROTOCOL_ERROR' });
        const result = full ? { rows: full.table.rows, snapshotVersion: full.snapshotVersion, nextCursor: null }
          : await client.queryTable(tableId, { columns: table.columns.map((column) => column.key), pageSize: 100, cursor: page.cursor, snapshotVersion: page.snapshotVersion }, { signal: controller.signal });
        if (!active()) return;
        current.snapshotVersion = result.snapshotVersion;
        setObservedVersion((previous) => Math.max(previous, table.version, result.snapshotVersion));
        setData({ client, tableId, table: { ...table, version: result.snapshotVersion }, capabilities, rows: result.rows, snapshot: full?.table, snapshotVersion: result.snapshotVersion, nextCursor: result.nextCursor }); setLoading(false); setStatus((previous) => previous === 'unavailable' ? 'ready' : previous);
        if (!current.ready) { current.ready = true; callbacks.current.onReady?.({ tableId, version: result.snapshotVersion }); }
      } catch (raw) {
        if (!active() || isAbort(raw)) return;
        const failure = asError(raw, l.readError); setLoading(false); setError(failure); setStatus('unavailable');
        if (isAccessFailure(failure)) setData(null);
        if (isConflict(failure)) { setStatus('conflict'); callbacks.current.onConflict?.(failure); }
        callbacks.current.onError?.(failure);
      }
    })();
    return () => controller.abort();
  }, [client, tableId, page, refresh]);
  const visible = data?.client === client && data?.tableId === tableId ? data : null;
  useEffect(() => {
    if (!visible || !client.subscribeTableEvents) return;
    const current = scope.current;
    const controller = new AbortController();
    const unsubscribe = client.subscribeTableEvents(tableId, {
      initialVersion: visible.table.version,
      signal: controller.signal,
      onEvent: (event) => { if (scope.current === current && event.tableId === tableId && Number.isInteger(event.version) && event.version > current.snapshotVersion) setObservedVersion((previous) => Math.max(previous, event.version)); },
      onError: (raw) => { if (scope.current === current && !isAbort(raw)) callbacks.current.onError?.(asError(raw)); },
    });
    return () => { controller.abort(); unsubscribe?.(); };
  }, [client, tableId, visible?.table.version, visible?.snapshotVersion]);
  useEffect(() => {
    if (isAccessFailure(error)) onTableInfo?.({ tableId, unavailable: true });
    else if (visible) onTableInfo?.({ tableId, name: visible.table.name, canCreateTable: visible.capabilities.features?.importXlsx === true });
  }, [client, tableId, visible?.table.name, visible?.capabilities.features?.importXlsx, onTableInfo, error]);
  const capabilities = visible?.table.capabilities || {};
  const editable = mode === 'edit' && permitted(capabilities, 'canCreateChangeSet') && !isAccessFailure(error);
  const report = (raw, current) => {
    if (scope.current !== current || current?.controller.signal.aborted || isAbort(raw)) return;
    const failure = asError(raw); setError(failure); setBusy(false);
    if (isAccessFailure(failure)) { setData(null); setProposal(null); setEditing(null); setStatus('unavailable'); }
    if (isConflict(failure)) { setStatus('conflict'); callbacks.current.onConflict?.(failure); }
    callbacks.current.onError?.(failure);
  };
  const reload = () => { setPage({ cursor: undefined, snapshotVersion: undefined, previous: [] }); setRefresh((n) => n + 1); setEditing(null); setPendingRequest(null); setSelection(EMPTY_SELECTION); };
  const openProposal = async ({ changeSetId }) => {
    const current = scope.current;
    if (!current) return;
    try {
      const result = verifyProposal(await client.getChangeSet(changeSetId, { signal: current.controller.signal }), tableId);
      if (scope.current !== current) return;
      setProposal({ client, tableId, changeSetId, baseVersion: result.baseVersion }); setStatus('pending'); callbacks.current.onProposalCreated?.({ changeSetId });
    } catch (raw) { report(raw, current); }
  };
  const createProposal = async (request) => {
    const current = scope.current;
    if (!current || !editable || busy) return;
    setPendingRequest(request); setBusy(true); setError(null); setStatus('pending');
    try {
      const result = verifyProposal(await client.createChangeSet(tableId, { baseVersion: request.baseVersion,
        ...(request.operations ? { operations: request.operations } : { changes: request.changes }),
        userIntent: request.userIntent || 'Manual cell edit' }, { idempotencyKey: request.key, signal: current.controller.signal }), tableId);
      if (scope.current !== current) return;
      setBusy(false); setEditing(null); setPendingRequest(null);
      setProposal({ client, tableId, changeSetId: result.changeSetId, baseVersion: result.baseVersion }); callbacks.current.onProposalCreated?.({ changeSetId: result.changeSetId });
      return { ok: true, staged: true };
    } catch (raw) { report(raw, current); return { ok: false }; }
  };
  const committed = (receipt) => { setProposal(null); setStatus('saved'); reload(); callbacks.current.onCommitted?.(receipt); };
  const childError = (failure) => { setError(failure); if (isAccessFailure(failure)) { setData(null); setProposal(null); setEditing(null); setStatus('unavailable'); } callbacks.current.onError?.(failure); };
  const exportExcel = async () => {
    const current = scope.current;
    try {
      const result = await client.exportTableXlsx(tableId, { snapshotVersion: visible.snapshotVersion }, { signal: current.controller.signal });
      if (scope.current !== current) return;
      const bytes = Uint8Array.from(atob(result.contentBase64), (char) => char.charCodeAt(0));
      const url = URL.createObjectURL(new Blob([bytes], { type: result.contentType }));
      const link = document.createElement('a'); link.href = url; link.download = result.filename; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (raw) { report(raw, current); }
  };
  const themeStyle = Object.fromEntries(Object.entries(theme || {}).filter(([key, value]) => /^--aitable-[\w-]+$/.test(key) && typeof value === 'string'));
  const currentProposal = proposal?.client === client && proposal?.tableId === tableId ? proposal : null;
  const workbenchTable = useMemo(() => visible ? {
    ...(visible.snapshot || {}),
    meta: visible.snapshot?.meta || { name: visible.table.name },
    columns: (visible.snapshot?.columns || visible.table.columns).map((column) => ({ ...column,
      id: column.id || column.key, writable: visible.table.columns.find((item) => item.key === column.key)?.writable !== false })),
    rows: visible.rows, version: visible.snapshotVersion,
  } : null, [visible]);
  const submitOperations = async (operations, options = {}) => {
    if (!visible || !editable || busy || currentProposal || pendingRequest) return { ok: false };
    // A displayed formula value is derived data and must not be copied into a
    // newly inserted row as an explicit write to a calculated column.
    const formulaKeys = new Set(workbenchTable.columns.filter((column) => column.expr || column.type === 'formula').map((column) => column.key));
    operations = operations.map((operation) => operation.op === 'add_row' ? { ...operation,
      cells: Object.fromEntries(Object.entries(operation.cells || {}).filter(([columnKey]) => !formulaKeys.has(columnKey))) } : operation);
    const simple = operations.every((op) => op.op === 'update_cell');
    return createProposal({ key: idempotencyKey(), baseVersion: visible.snapshotVersion,
      ...(simple ? { changes: operations.map((op) => ({ kind: 'setCell', rowId: op.target.value, columnKey: op.column_key, value: op.value })) } : { operations }),
      userIntent: options.userIntent });
  };
  const historyProposal = async (action) => {
    const current = scope.current;
    if (!current || !visible || !editable || busy || currentProposal) return;
    setBusy(true);
    try {
      const method = action === 'redo' ? client.createRedoProposal : client.createUndoProposal;
      const result = verifyProposal(await method.call(client, tableId, { baseVersion: visible.snapshotVersion }, { idempotencyKey: idempotencyKey(), signal: current.controller.signal }), tableId);
      if (scope.current !== current) return;
      setProposal({ client, tableId, changeSetId: result.changeSetId, baseVersion: result.baseVersion });
      setBusy(false); setStatus('pending'); callbacks.current.onProposalCreated?.({ changeSetId: result.changeSetId });
    } catch (raw) { report(raw, current); }
  };
  const changed = visible && observedVersion > Math.min(visible.snapshotVersion, editing?.baseVersion ?? Infinity, pendingRequest?.baseVersion ?? Infinity, currentProposal?.baseVersion ?? Infinity);
  return h('div', { className: 'aitable-root', style: { ...themeStyle, height }, lang: locale, 'data-table-id': tableId, 'data-testid': 'aitable-root' },
    mode === 'edit' && excelOpen && h(ExcelDialog, { key: clientIdentity(client), client, locale, onClose: () => setExcelOpen(false), onCreated: (id) => { setExcelOpen(false); onTableCreated?.(id); onTableChange?.(id); }, onError: (raw) => report(raw, scope.current) }),
    errorView(error), changed && h('p', { className: 'aitable-notice', role: 'status' }, l.changed),
    pendingRequest && !busy && h('div', { className: 'aitable-notice' }, h('span', null, l.previewFailed), button(l.retry, () => createProposal(pendingRequest), { disabled: isConflict(error) }), button(l.cancel, () => { setPendingRequest(null); setEditing(null); setStatus('ready'); })),
    h('div', { className: 'aitable-body', 'data-agent-open': Boolean(agent && showAgent && visible) }, h('div', { className: 'aitable-main' },
      h('nav', { className: 'aitable-open-tabs', role: 'tablist', 'aria-label': String(locale).startsWith('zh') ? '已打开的表格' : 'Open tables' },
        ...(tabs.length ? tabs : [{ tableId, name: visible?.table.name || tableId }]).map((item) => h('div', { key: item.tableId, className: item.tableId === tableId ? 'active' : undefined },
          button(item.name || item.tableId, () => onSelectTable?.(item.tableId), { role: 'tab', 'aria-selected': item.tableId === tableId, tabIndex: item.tableId === tableId ? 0 : -1, title: item.name || item.tableId,
            onKeyDown(event) {
              if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
              const entries = [...event.currentTarget.closest('[role=tablist]').querySelectorAll('[role=tab]')];
              const index = entries.indexOf(event.currentTarget), next = event.key === 'Home' ? 0 : event.key === 'End' ? entries.length - 1 : (index + (event.key === 'ArrowLeft' ? -1 : 1) + entries.length) % entries.length;
              event.preventDefault(); entries[next]?.click(); entries[next]?.focus();
            } }),
          item.tableId !== tableId && button(h(WorkbenchIcon, { name: 'close' }), () => onCloseTab?.(item.tableId), { 'aria-label': `${String(locale).startsWith('zh') ? '关闭标签' : 'Close tab'} ${item.name || item.tableId}` })))),
      features.toolbar !== false && h('div', { className: 'aitable-toolbar', role: 'toolbar', 'aria-label': 'AITable' },
        h('span', { className: 'aitable-table-summary' }, visible ? `v${visible.snapshotVersion} · ${visible.rows.length} ${String(locale).startsWith('zh') ? '行' : 'rows'} · ${visible.table.columns.length} ${String(locale).startsWith('zh') ? '列' : 'columns'}` : l.loading),
        agent && button(String(locale).startsWith('zh') ? (showAgent ? '收起 AI 助手' : '展开 AI 助手') : (showAgent ? 'Hide AI assistant' : 'Show AI assistant'), () => setShowAgent((value) => !value), { 'aria-expanded': showAgent }),
        button(l.refresh, reload, { disabled: busy || loading }),
        features.history !== false && permitted(capabilities, 'canReadHistory') && button(l.history, () => setShowHistory((value) => !value), { 'aria-pressed': showHistory }),
        mode === 'edit' && features.importExcel !== false && visible?.capabilities.features?.importXlsx && button(String(locale).startsWith('zh') ? '导入 Excel' : 'Import Excel', () => setExcelOpen(true), { disabled: busy }),
        features.exportExcel !== false && visible?.capabilities.features?.exportXlsx && button(String(locale).startsWith('zh') ? '导出 Excel' : 'Export Excel', exportExcel, { disabled: busy }),
        button(String(locale).startsWith('zh') ? '撤销' : 'Undo', () => historyProposal('undo'), { disabled: !editable || busy || !!currentProposal || !permitted(capabilities, 'canUndo') || !(visible?.snapshotVersion > 1) }),
        button(String(locale).startsWith('zh') ? '重做' : 'Redo', () => historyProposal('redo'), { disabled: !editable || busy || !!currentProposal || !permitted(capabilities, 'canRedo') || typeof client.createRedoProposal !== 'function' || !(visible?.snapshotVersion > 1) }),
        !editable && h('span', null, l.readOnly)),
      loading && h('p', { role: 'status' }, l.loading),
      visible && h(GridWorkbench, { key: tableId, table: workbenchTable, tableId, locale,
        editable, busy: busy || Boolean(currentProposal) || Boolean(pendingRequest), toolbar: features.toolbar !== false,
        onOperations: submitOperations, onSelectionChange: (next) => { setSelection(next); callbacks.current.onSelectionChange?.(next); },
        onError: (failure) => report(failure, scope.current), onReload: reload,
        onUndo: () => historyProposal('undo'), onRedo: () => historyProposal('redo'),
        canUndo: permitted(capabilities, 'canUndo') && visible.snapshotVersion > 1,
        canRedo: permitted(capabilities, 'canRedo') && typeof client.createRedoProposal === 'function' && visible.snapshotVersion > 1,
        parseValue, displayValue, labels: l, toggleNavigation: onToggleNavigation,
        toggleAgent: () => setShowAgent((value) => !value), scopeKey: `${clientIdentity(client)}:${tableId}` }),
      visible && (visible.nextCursor || page.previous.length > 0) && h('div', { className: 'aitable-pagination' }, button(l.previous, () => { const previous = [...page.previous]; const cursor = previous.pop(); setSelection(EMPTY_SELECTION); setEditing(null); setPage({ ...page, cursor, previous }); }, { disabled: loading || busy || !page.previous.length }),
        h('span', null, `${visible.rows.length} / ${visible.table.rowCount}`), button(l.next, () => { setSelection(EMPTY_SELECTION); setEditing(null); setPage({ cursor: visible.nextCursor, snapshotVersion: visible.snapshotVersion, previous: [...page.previous, page.cursor] }); }, { disabled: loading || busy || !visible.nextCursor })),
      currentProposal && h(ChangeSetPreview, { client, tableId, changeSetId: currentProposal.changeSetId, locale, canCommit: mode === 'edit' && permitted(capabilities, 'canReviewChangeSet') && permitted(capabilities, 'canCommitChangeSet'), onCommitted: committed, onCancelled: () => { setProposal(null); setStatus('ready'); }, onConflict: (failure) => { setStatus('conflict'); callbacks.current.onConflict?.(failure); }, onError: childError }),
      showHistory && visible && permitted(capabilities, 'canReadHistory') && h(HistoryPanel, { client, tableId, version: visible.table.version, locale, canUndo: editable && permitted(capabilities, 'canUndo'), onProposalCreated: openProposal, onError: childError })),
      agent && visible && h('div', { className: 'aitable-agent-container', hidden: !showAgent }, h(AgentPanel, { client, agent, tableId, tableName: visible.table.name, workspaceName, onClose: () => setShowAgent(false), snapshotVersion: visible.snapshotVersion, selection, locale, onProposalCreated: openProposal, onError: (failure) => callbacks.current.onError?.(failure) }))),
    h('div', { className: 'aitable-status aitable-screen-reader', role: 'status' }, `${status === 'saved' ? l.saved : status === 'pending' ? l.pending : status === 'conflict' ? l.conflict : status === 'unavailable' ? l.unavailable : l.ready}${visible ? ` · ${l.version} ${visible.snapshotVersion}` : ''}`),
  );
}

/** Native workbench shell. Authentication and saved data remain owned by the host. */
export function AITable(props) {
  const host = useRef(null);
  const [hostWidth, setHostWidth] = useState(null);
  const [activeState, setActive] = useState({ client: props.client, tableId: props.tableId });
  const active = activeState.client === props.client ? activeState.tableId : props.tableId;
  const [navigation, setNavigation] = useState(true), [supported, setSupported] = useState(false);
  const [catalogRevision, setCatalogRevision] = useState(0), [createOpen, setCreateOpen] = useState(false);
  const [record, setRecord] = useState({ client: props.client, items: [], info: null });
  const owner = useRef(props.client); owner.current = props.client;
  const current = record.client === props.client ? record : { items: [], info: null };
  const zh = String(props.locale || 'zh-CN').startsWith('zh');
  useEffect(() => { setActive({ client: props.client, tableId: props.tableId }); setCreateOpen(false); }, [props.tableId, props.client]);
  useEffect(() => { setSupported(typeof props.client.listTables === 'function'); }, [props.client]);
  useEffect(() => {
    const measure = () => { const width = host.current?.getBoundingClientRect().width; if (width > 0) setHostWidth(width); };
    measure();
    const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(measure) : null;
    observer?.observe(host.current);
    window.addEventListener('resize', measure);
    return () => { observer?.disconnect(); window.removeEventListener('resize', measure); };
  }, []);
  const compactNavigation = hostWidth !== null && hostWidth <= 1080;
  const compactAgent = hostWidth !== null && hostWidth < 1280;
  useEffect(() => { if (props.features?.toolbar === false) setNavigation(true); else if (compactNavigation) setNavigation(false); }, [compactNavigation, props.features?.toolbar]);
  const onInfo = useCallback((info) => {
    if (owner.current !== props.client) return;
    if (info.unavailable) { setRecord({ client: props.client, items: [], info: null }); return; }
    setRecord((previous) => {
      const items = previous.client === props.client ? previous.items : [];
      const existing = items.some((item) => item.tableId === info.tableId);
      return { client: props.client, info, items: existing ? items.map((item) => item.tableId === info.tableId ? { tableId: info.tableId, name: info.name } : item) : [...items, { tableId: info.tableId, name: info.name }].slice(-12) };
    });
  }, [props.client]);
  const select = (id) => {
    if (id !== active) { setActive({ client: props.client, tableId: id }); props.onTableChange?.(id); }
    if (compactNavigation && props.features?.toolbar !== false) setNavigation(false);
  };
  const themeStyle = Object.fromEntries(Object.entries(props.theme || {}).filter(([key, value]) => /^--aitable-[\w-]+$/.test(key) && typeof value === 'string'));
  const created = (id) => { setCreateOpen(false); setCatalogRevision((value) => value + 1); select(id); };
  const canCreate = props.mode !== 'view' && props.features?.createTable !== false && current.info?.canCreateTable && typeof props.client.createTable === 'function';
  return h('div', { ref: host, className: 'aitable-host', lang: props.locale || 'zh-CN', style: { ...themeStyle, height: props.height ?? 640 } },
    props.features?.toolbar !== false && h('header', { className: 'aitable-appbar aitable-surface' },
      h('strong', { className: 'aitable-app-title' }, props.title || (zh ? 'AI 表格助手' : 'AI Table Assistant')),
      h('div', { className: 'aitable-app-actions' },
        supported && props.features?.navigation !== false && button(h(React.Fragment, null, h(WorkbenchIcon, { name: 'menu' }), zh ? '表格' : 'Tables'), () => setNavigation((value) => !value), { className: 'aitable-navigation-toggle', 'aria-label': zh ? '切换表格导航' : 'Toggle table navigation', 'aria-expanded': navigation }),
        props.workspaceName && h('span', { className: 'aitable-workspace-label' }, h('small', null, zh ? '工作区' : 'Workspace'), props.workspaceName),
        props.headerActions)),
    h('div', { className: 'aitable-workspace' },
      supported && props.features?.navigation !== false && h(TableNavigation, { client: props.client, tableId: active, locale: props.locale, workspaceName: props.workspaceName, onSelect: select, refreshKey: catalogRevision, showTabs: false, hidden: !navigation, compact: compactNavigation && props.features?.toolbar !== false,
        onClose: props.features?.toolbar !== false ? () => setNavigation(false) : undefined,
        onCreate: canCreate ? () => props.onCreateTable ? props.onCreateTable() : setCreateOpen(true) : undefined }),
      h(AITableView, { ...props, tableId: active, height: '100%', onTableChange: select, onTableCreated: () => setCatalogRevision((value) => value + 1), onToggleNavigation: () => setNavigation((value) => !value),
        workspaceName: props.workspaceName, compactAgent, onTableInfo: onInfo, tabs: current.items, onSelectTable: select,
        onCloseTab: (id) => setRecord((previous) => previous.client === props.client ? { ...previous, items: previous.items.filter((item) => item.tableId !== id) } : previous) })),
    createOpen && canCreate && h(CreateTableDialog, { key: clientIdentity(props.client), client: props.client, locale: props.locale, onClose: () => setCreateOpen(false), onCreated: created, onError: props.onError }));
}
