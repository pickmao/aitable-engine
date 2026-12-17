import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import { AITableError } from '@aitable/client';
import { WorkbenchIcon } from './workbench/index.js';

const h = React.createElement;
const EMPTY_SELECTION = { rowIds: [], columnKeys: [] };
const copy = {
  zh: {
    agent: '客户 Agent', title: '对话', subtitle: '描述你想怎么调整表格。', ready: '就绪', busy: '运行中', attention: '待处理', unavailable: '未连接',
    welcome: '告诉我你想怎么调整表格。我会先给出变更预览，只有确认后才会写入。', you: '你', message: '消息', send: '发送', cancel: '取消', recover: '恢复运行状态',
    running: 'Agent 正在运行', completed: 'Agent 已完成，提案仍需确认。', cancelled: 'Agent 已取消', failed: '运行失败', review: '查看提案',
    disconnected: '连接中断，可重试或恢复运行状态。', noAgent: '未配置 Agent 接口。', pending: '等待确认', proposal: '变更提案', proposalHelp: '先查看真实变更，确认后才会写入表格。',
    target: '当前操作', details: '表格详情', noTable: '尚未选择表格', version: '版本', selection: '当前选区', noSelection: '未选择单元格', rows: '行', columns: '列', close: '收起 AI 助手',
    placeholder: '描述当前表格需要怎样调整，先生成预览', keyboard: 'Enter 发送 · Shift + Enter 换行', suggestions: '建议指令', summarize: '总结当前表格的字段及用途', analyze: '分析当前表格的数值分布', explain: '解释当前选区的内容',
  },
  en: {
    agent: 'Your Agent', title: 'Chat', subtitle: 'Describe how you want to adjust this table.', ready: 'Ready', busy: 'Running', attention: 'Needs attention', unavailable: 'Not connected',
    welcome: 'Tell me how you want to adjust this table. I will show a change preview first; changes are saved only after you confirm.', you: 'You', message: 'Message', send: 'Send', cancel: 'Cancel', recover: 'Recover run',
    running: 'Agent is running', completed: 'Agent finished. Proposals still need confirmation.', cancelled: 'Agent cancelled', failed: 'Run failed', review: 'Review proposal',
    disconnected: 'Connection interrupted. Retry or recover the run.', noAgent: 'No Agent transport configured.', pending: 'Pending confirmation', proposal: 'Change proposal', proposalHelp: 'Review the actual changes before approving a save.',
    target: 'Current target', details: 'Table details', noTable: 'No table selected', version: 'Version', selection: 'Current selection', noSelection: 'No cells selected', rows: 'rows', columns: 'columns', close: 'Hide AI assistant',
    placeholder: 'Describe a change to this table; preview it first', keyboard: 'Enter to send · Shift + Enter for a new line', suggestions: 'Suggested prompts', summarize: 'Summarize the fields in this table and their uses', analyze: 'Analyze the numeric values in this table', explain: 'Explain the contents of the current selection',
  },
};
const idempotencyKey = () => globalThis.crypto?.randomUUID?.() || `aitable-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
const isAbort = (error) => error?.name === 'AbortError';
const asError = (error) => error instanceof AITableError ? error : new AITableError({ code: error?.code || 'CLIENT_ERROR', message: error?.message || 'AITable request failed', retryable: error?.retryable ?? true, requestId: error?.requestId, status: error?.status, details: error?.details, cause: error });
const useLatest = (value) => { const ref = useRef(value); ref.current = value; return ref; };
const emptyState = (identity) => ({ identity, status: 'idle', text: '', progress: '', proposals: [], error: null, runId: null, turnId: null, userMessage: '', history: [] });
const activeStatus = (status) => ['starting', 'running', 'queued'].includes(status);
const protocolError = (message) => Object.assign(new Error(message), { code: 'PROTOCOL_ERROR', retryable: false, requestId: '' });

function verifyRun(run, runId) {
  if (run?.runId !== runId || !['queued', 'running', 'completed', 'cancelled', 'failed'].includes(run.status) || !Array.isArray(run.changeSetIds) || run.changeSetIds.some((id) => typeof id !== 'string')) throw protocolError('The Agent returned an invalid or unrelated run');
  return run;
}

function verifyProposal(proposal, tableId) {
  if (!proposal?.changeSetId || (tableId && proposal.tableId !== tableId) || !Number.isInteger(proposal.revision) || !proposal.contentDigest) throw protocolError('The service returned an invalid or unrelated proposal');
  return { ...proposal };
}

/** Customer-owned Agent transport. Only the customer service can supply a reviewable proposal. */
export function AgentPanel({ client, agent, tableId, tableName, workspaceName, snapshotVersion, selection = EMPTY_SELECTION, locale, onProposalCreated, onError, onClose }) {
  const l = copy[String(locale || 'zh-CN').startsWith('zh') ? 'zh' : 'en'];
  const callbacks = useLatest({ onProposalCreated, onError });
  const identity = useMemo(() => ({}), [client, agent, tableId]);
  // Gate the rendered conversation immediately when identity changes, before effects run.
  const identityRef = useLatest(identity);
  const [draft, setDraft] = useState({ identity, value: '' });
  const [storedState, setState] = useState(() => emptyState(identity));
  const state = storedState.identity === identity ? storedState : emptyState(identity);
  const message = draft.identity === identity ? draft.value : '';
  const setMessage = (value) => setDraft({ identity, value });
  const scope = useRef(null);
  const fieldId = useId();
  const inputRef = useRef(null);
  const listRef = useRef(null);
  const followRef = useRef(true);
  const composingRef = useRef(false);

  useEffect(() => {
    const current = { identity, controller: new AbortController(), seen: new Set(), runId: null, conversationId: undefined, startRequest: null, lastEventId: undefined, streaming: false, starting: false };
    scope.current = current;
    setDraft({ identity, value: '' }); setState(emptyState(identity));
    followRef.current = true; composingRef.current = false;
    return () => { current.controller.abort(); if (scope.current === current) scope.current = null; };
  }, [identity]);

  useEffect(() => {
    if (followRef.current && listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [identity, state.text, state.progress, state.status, state.proposals, state.history]);

  const isCurrent = (current) => scope.current === current && identityRef.current === current.identity && !current.controller.signal.aborted;
  const report = (raw, current) => {
    if (!isCurrent(current) || isAbort(raw)) return;
    const error = asError(raw); setState((s) => ({ ...s, status: 'interrupted', error })); callbacks.current.onError?.(error);
  };
  const stream = async (current) => {
    if (current.streaming) return;
    current.streaming = true;
    try {
      let terminal = false;
      for await (const event of agent.events(current.runId, { after: current.lastEventId, signal: current.controller.signal })) {
        if (!isCurrent(current)) break;
        if (event.runId !== current.runId || !event.eventId || current.seen.has(event.eventId)) continue;
        current.seen.add(event.eventId); current.lastEventId = event.eventId;
        if (event.type === 'text_delta') setState((s) => ({ ...s, text: (s.text + event.text).slice(-50000) }));
        if (event.type === 'progress') setState((s) => ({ ...s, progress: String(event.message) }));
        if (event.type === 'proposal' && typeof event.changeSetId === 'string') setState((s) => ({ ...s, proposals: [...new Set([...s.proposals, event.changeSetId])].slice(-128) }));
        if (event.type === 'completed' || event.type === 'cancelled') { terminal = true; setState((s) => ({ ...s, status: event.type, progress: '' })); break; }
        if (event.type === 'error') throw Object.assign(new Error(event.message), { code: event.code, retryable: event.retryable, requestId: '' });
      }
      if (!terminal && isCurrent(current)) {
        const run = verifyRun(await agent.get(current.runId, { signal: current.controller.signal }), current.runId);
        if (!isCurrent(current)) return;
        setState((s) => ({ ...s, status: ['completed', 'cancelled', 'failed'].includes(run.status) ? run.status : 'interrupted', proposals: [...new Set([...s.proposals, ...run.changeSetIds])].slice(-128) }));
      }
    } catch (error) { report(error, current); }
    finally { current.streaming = false; }
  };
  const start = async (event) => {
    event?.preventDefault();
    const current = scope.current;
    if (!agent || !current || !isCurrent(current) || current.streaming || current.starting || activeStatus(state.status) || !message.trim()) return;
    if (!current.startRequest || current.startRequest.message !== message || current.startRequest.version !== snapshotVersion)
      current.startRequest = { message, version: snapshotVersion, selection: { ...selection, rowIds: [...(selection.rowIds || [])], columnKeys: [...(selection.columnKeys || [])] }, key: idempotencyKey() };
    const request = current.startRequest;
    current.starting = true; followRef.current = true;
    setState((previous) => {
      const old = previous.identity === identity ? previous : emptyState(identity);
      const history = old.turnId && old.turnId !== request.key ? [...old.history, { ...old, history: undefined, identity: undefined }].slice(-16) : old.history;
      return { ...emptyState(identity), history, status: 'starting', turnId: request.key, userMessage: request.message };
    });
    try {
      const run = await agent.start({ tableId, message: request.message, snapshotVersion: request.version, selection: request.selection, conversationId: current.conversationId }, { idempotencyKey: request.key, signal: current.controller.signal });
      if (!isCurrent(current)) return;
      if (typeof run.runId !== 'string' || !run.runId || typeof run.conversationId !== 'string') throw protocolError('The Agent did not return a run ID');
      current.runId = run.runId; current.conversationId = run.conversationId; current.lastEventId = undefined; current.seen.clear();
      current.startRequest = null;
      setState((s) => ({ ...s, status: 'running', runId: run.runId })); setMessage('');
      await stream(current);
    } catch (error) { report(error, current); }
    finally { current.starting = false; }
  };
  const recover = async () => {
    const current = scope.current;
    if (!current?.runId || !isCurrent(current) || current.streaming) return;
    try {
      const run = verifyRun(await agent.get(current.runId, { signal: current.controller.signal }), current.runId);
      if (!isCurrent(current)) return;
      setState((s) => ({ ...s, error: null, status: run.status, progress: '', proposals: [...new Set([...s.proposals, ...run.changeSetIds])].slice(-128) }));
      if (run.status === 'queued' || run.status === 'running') await stream(current);
    } catch (error) { report(error, current); }
  };
  const cancel = async () => {
    const current = scope.current;
    if (!current?.runId || !isCurrent(current)) return;
    try {
      const result = await agent.cancel(current.runId, { signal: current.controller.signal });
      if (!isCurrent(current)) return;
      if (result.status === 'finished') {
        const run = verifyRun(await agent.get(current.runId, { signal: current.controller.signal }), current.runId);
        if (isCurrent(current)) setState((s) => ({ ...s, status: run.status, progress: '' }));
      }
    } catch (error) { report(error, current); }
  };
  const review = async (changeSetId) => {
    const current = scope.current;
    if (!current || !isCurrent(current)) return;
    try {
      const proposal = verifyProposal(await client.getChangeSet(changeSetId, { signal: current.controller.signal }), tableId);
      if (isCurrent(current)) callbacks.current.onProposalCreated?.({ changeSetId: proposal.changeSetId });
    } catch (error) { report(error, current); }
  };

  const active = activeStatus(state.status);
  const statusText = (turn) => turn.status === 'completed' ? l.completed : turn.status === 'cancelled' ? l.cancelled : activeStatus(turn.status) ? l.running : turn.status === 'interrupted' ? l.disconnected : turn.status === 'failed' ? l.failed : '';
  const button = (label, handler, props = {}) => h('button', { type: 'button', onClick: handler, ...props }, label);
  const renderTurn = (turn, current = false) => h(React.Fragment, { key: turn.turnId },
    h('article', { className: 'aitable-agent-message aitable-agent-message-user' }, h('strong', null, l.you), h('div', { className: 'aitable-agent-user-text' }, turn.userMessage)),
    h('article', { className: 'aitable-agent-message aitable-agent-message-ai' }, h('strong', null, 'AI'),
      turn.text && h('div', { className: 'aitable-agent-text' }, turn.text),
      turn.progress && h('p', { className: 'aitable-agent-progress' }, turn.progress),
      statusText(turn) && h('p', { className: 'aitable-agent-run-status', role: current ? 'status' : undefined }, statusText(turn)),
      turn.error && h('div', { className: 'aitable-agent-error', role: current ? 'alert' : undefined }, h('strong', null, turn.error.code), h('p', null, turn.error.message)),
      turn.proposals.length > 0 && h('ul', { className: 'aitable-agent-proposals' }, ...turn.proposals.map((id) => h('li', { key: id, className: 'aitable-agent-proposal' },
        h('div', { className: 'aitable-agent-proposal-heading' }, h('strong', null, l.proposal), h('span', null, l.pending)),
        h('p', null, l.proposalHelp), button(`${l.review} ${id}`, () => review(id))))),
      current && h('div', { className: 'aitable-agent-run-actions' }, active && state.runId && button(l.cancel, cancel), !active && state.runId && button(l.recover, recover))));
  const rowCount = selection.rowIds?.length || 0;
  const columnCount = selection.columnKeys?.length || 0;
  const suggestions = [l.summarize, rowCount && columnCount ? l.explain : (l === copy.zh ? '总结当前表格的主要内容' : 'Summarize the main contents of this table'), l.analyze];
  const badge = !agent ? l.unavailable : active ? l.busy : ['interrupted', 'failed'].includes(state.status) ? l.attention : l.ready;

  return h('section', { className: 'aitable-agent aitable-surface', 'aria-label': l.agent },
    h('header', { className: 'aitable-agent-header' }, h('div', null, h('h3', null, l.title), h('p', null, l.subtitle)), h('div', { className: 'aitable-agent-header-actions' }, h('span', { className: `aitable-agent-badge ${!agent ? 'is-unavailable' : active ? 'is-running' : ['interrupted', 'failed'].includes(state.status) ? 'is-attention' : 'is-ready'}` }, badge), onClose && button(h(WorkbenchIcon, { name: 'close' }), onClose, { className: 'aitable-agent-close', 'aria-label': l.close, title: l.close }))),
    h('div', { className: 'aitable-agent-messages', ref: listRef, role: 'log', 'aria-live': 'polite', 'aria-label': l.title,
      onScroll: (event) => { const list = event.currentTarget; followRef.current = list.scrollHeight - list.scrollTop - list.clientHeight < 80; } },
      h('article', { className: 'aitable-agent-message aitable-agent-message-ai aitable-agent-welcome' }, h('strong', null, 'AI'), h('p', null, l.welcome)),
      ...state.history.map((turn) => renderTurn(turn)), state.turnId && renderTurn(state, true),
      !agent && h('p', { className: 'aitable-agent-unavailable', role: 'status' }, l.noAgent)),
    h('form', { className: 'aitable-agent-composer', onSubmit: start },
      h('div', { className: 'aitable-agent-context' }, h('strong', null, `${l.target}: ${workspaceName ? `${workspaceName} / ` : ''}${tableName || tableId || l.noTable}`),
        h('details', null, h('summary', null, l.details), h('div', null, tableId || '—'), h('div', null, `${l.version}: ${snapshotVersion ?? '—'}`))),
      h('p', { className: 'aitable-agent-selection' }, `${l.selection}: ${rowCount && columnCount ? `${rowCount} ${l.rows} × ${columnCount} ${l.columns}` : l.noSelection}`),
      !state.turnId && h('div', { className: 'aitable-agent-suggestions', 'aria-label': l.suggestions }, ...suggestions.map((prompt) => button(prompt, () => { setMessage(prompt); inputRef.current?.focus(); }, { key: prompt, disabled: active || !agent }))),
      h('label', { className: 'aitable-agent-label', htmlFor: fieldId }, l.message),
      h('textarea', { id: fieldId, ref: inputRef, className: 'aitable-agent-input', 'aria-label': l.message, value: message, onChange: (event) => setMessage(event.target.value), disabled: active || !agent, maxLength: 10000, placeholder: l.placeholder,
        onCompositionStart: () => { composingRef.current = true; }, onCompositionEnd: () => { composingRef.current = false; },
        onKeyDown: (event) => { if (event.key === 'Enter' && !event.shiftKey && !composingRef.current && !event.isComposing && !event.nativeEvent?.isComposing && event.keyCode !== 229) { event.preventDefault(); void start(event); } } }),
      h('div', { className: 'aitable-agent-composer-footer' }, h('span', null, l.keyboard), h('button', { type: 'submit', className: 'aitable-agent-send', disabled: active || !agent || !message.trim() }, l.send))));
}
