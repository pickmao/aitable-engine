import assert from 'node:assert/strict';
import test from 'node:test';
import { execFileSync } from 'node:child_process';
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://customer.local/' });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
Object.defineProperty(globalThis, 'navigator', { value: dom.window.navigator, configurable: true });
globalThis.HTMLElement = dom.window.HTMLElement;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const { default: React, act } = await import('react');
const { createRoot } = await import('react-dom/client');
const { renderToString } = await import('react-dom/server');
const { AITable, AgentPanel, ChangeSetPreview, HistoryPanel } = await import('../index.js');
const h = React.createElement;

function customerService(options = {}) {
  const values = { price: 100, enabled: false, note: null };
  let version = 1, serial = 0, loseReceipt = options.loseReceipt;
  const calls = { creates: [], reviews: [], commits: [], cancels: [], unsubscribed: 0, queries: [] };
  const proposals = new Map();
  const receipts = new Map();
  const capabilities = { canCreateChangeSet: true, canReviewChangeSet: true, canCommitChangeSet: true, canReadHistory: true, canUndo: true, ...options.capabilities };
  const client = {
    async getCapabilities() { return { protocolVersion: '1.0', features: {} }; },
    async getTable(id) { return { tableId: id, name: `Customer ${id}`, version, rowCount: 1, columns: [{ key: 'price', title: 'Quote', type: 'number' }, { key: 'enabled', title: 'Enabled', type: 'boolean' }, { key: 'note', title: 'Note', type: 'text' }], capabilities }; },
    async queryTable(id, query) { calls.queries.push({ id, query }); return { snapshotVersion: version, rows: [{ id: 'supplier-1', cells: { ...values } }], nextCursor: null }; },
    async createChangeSet(id, input, opts) {
      calls.creates.push({ id, input, opts });
      const previous = [...proposals.values()].find((p) => p.key === opts.idempotencyKey);
      if (previous) return previous;
      const proposal = { changeSetId: `proposal-${++serial}`, tableId: id, baseVersion: input.baseVersion, revision: 1, contentDigest: `digest-${serial}`, status: 'pending', changes: input.changes, key: opts.idempotencyKey };
      proposals.set(proposal.changeSetId, proposal);
      return proposal;
    },
    async getChangeSet(id) { const proposal = proposals.get(id); if (!proposal) throw new Error('Proposal missing'); return proposal; },
    async getChangeSetDiff(id) { const p = proposals.get(id); return { total: p.changes.length, items: p.changes.map((change) => ({ rowId: change.rowId, columnKey: change.columnKey, before: values[change.columnKey], after: change.value })), nextCursor: null }; },
    async reviewChangeSet(id, input) { calls.reviews.push({ id, input }); return { status: 'approved' }; },
    async commitChangeSet(id, input, opts) {
      calls.commits.push({ id, input, opts });
      if (!receipts.has(id)) {
        const p = proposals.get(id);
        for (const change of p.changes) values[change.columnKey] = change.value;
        version += 1;
        p.status = 'committed';
        receipts.set(id, { tableId: p.tableId, changeSetId: id, transactionId: `tx-${serial}`, version, committedAt: '2026-10-14T01:00:00Z' });
      }
      if (loseReceipt) { loseReceipt = false; throw Object.assign(new Error('Response lost'), { code: 'SERVICE_UNAVAILABLE', retryable: true }); }
      return receipts.get(id);
    },
    async cancelChangeSet(id) { calls.cancels.push(id); return { status: 'cancelled' }; },
    async getHistory() { return { items: [], nextCursor: null }; },
    subscribeTableEvents() { return () => { calls.unsubscribed += 1; }; },
  };
  return { client, calls, values, proposals };
}

async function mount(Component, props) {
  const element = document.createElement('div'); document.body.append(element);
  const root = createRoot(element);
  await act(async () => root.render(h(Component, props)));
  return { element, async update(next) { await act(async () => root.render(h(Component, next))); }, async close() { await act(async () => root.unmount()); element.remove(); } };
}
const namedButton = (element, name) => [...element.querySelectorAll('button')].find((b) => b.textContent === name);
const cell = (element, name) => [...element.querySelectorAll('[role=gridcell]')].find((node) => node.getAttribute('aria-label') === name);
async function click(element) { assert.ok(element, 'Expected button exists'); await act(async () => element.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))); }
async function edit(element, name, value) {
  const target = cell(element, name); assert.ok(target, `Expected ${name}`);
  await act(async () => target.dispatchEvent(new window.MouseEvent('dblclick', { bubbles: true })));
  const input = element.querySelector('[aria-label="Edit cell"]'); assert.ok(input);
  const proto = input.tagName === 'SELECT' ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(input, value);
    input.dispatchEvent(new window.Event(input.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
  });
  await click(namedButton(element, 'Preview change'));
}

test('SSR renders without requests or browser globals', () => {
  const source = `import React from 'react'; import {renderToString} from 'react-dom/server'; import {AITable} from './packages/react/index.js'; if (typeof window !== 'undefined') throw Error('Unexpected browser globals'); const client = new Proxy({}, {get() {throw Error('SSR cannot read client');}}); console.log(renderToString(React.createElement(AITable, {client, tableId:'orders', locale:'en'})));`;
  const html = execFileSync(process.execPath, ['--input-type=module', '-e', source], { cwd: new URL('../../../', import.meta.url), encoding: 'utf8' });
  assert.match(html, /data-table-id="orders"/);
  assert.doesNotMatch(html, /iframe/);
});

test('query pagination keeps the original snapshot and resets selection', async () => {
  const { client } = customerService(); const queries = [];
  client.getTable = async (id) => ({ tableId: id, name: 'Paged', version: 7, rowCount: 2, columns: [{ key: 'price', title: 'Quote', type: 'number' }], capabilities: { canCreateChangeSet: true } });
  client.queryTable = async (_id, input) => { queries.push(input); return { snapshotVersion: 7, rows: [{ id: input.cursor ? 'r2' : 'r1', cells: { price: input.cursor ? 200 : 100 } }], nextCursor: input.cursor ? null : 'page-2' }; };
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en' });
  try {
    await click(namedButton(view.element, 'Next page'));
    assert.deepEqual(queries[1], { columns: ['price'], pageSize: 100, cursor: 'page-2', snapshotVersion: 7 });
    assert.ok(cell(view.element, 'Quote: 200'));
    await click(namedButton(view.element, 'Previous page'));
    assert.equal(queries[2].snapshotVersion, 7);
    assert.equal(queries[2].cursor, undefined);
    assert.ok(cell(view.element, 'Quote: 100'));
  } finally { await view.close(); }
});

test('history creates an undo proposal and cannot directly commit', async () => {
  const { client, calls } = customerService(); let undoInput; const opened = [];
  client.getHistory = async () => ({ items: [{ transactionId: 'tx-previous', version: 3, committedAt: '2026-10-14T00:00:00Z' }], total: 1, nextCursor: null });
  client.createUndoProposal = async (id, input, opts) => { undoInput = { id, input, opts }; return { changeSetId: 'undo-proposal', tableId: id, baseVersion: input.baseVersion, revision: 1, contentDigest: 'undo-digest', status: 'pending' }; };
  const view = await mount(HistoryPanel, { client, tableId: 'orders', version: 3, canUndo: true, locale: 'en', onProposalCreated: (event) => opened.push(event) });
  try {
    await click(namedButton(view.element, 'Preview undo'));
    assert.deepEqual(undoInput.input, { transactionId: 'tx-previous', baseVersion: 3 });
    assert.ok(undoInput.opts.idempotencyKey);
    assert.deepEqual(opened, [{ changeSetId: 'undo-proposal' }]);
    assert.equal(calls.commits.length, 0);
  } finally { await view.close(); }
});

test('multiple instances and their subscriptions remain independent', async () => {
  const first = customerService(), second = customerService();
  const view1 = await mount(AITable, { client: first.client, tableId: 'first', locale: 'en' });
  const view2 = await mount(AITable, { client: second.client, tableId: 'second', locale: 'en' });
  try {
    await edit(view1.element, 'Quote: 100', '130');
    assert.equal(first.calls.creates.length, 1);
    assert.equal(second.calls.creates.length, 0);
    assert.equal(view2.element.querySelector('.aitable-preview'), null);
    await click(namedButton(view1.element, 'Approve and save'));
    assert.equal(first.values.price, 130);
    assert.equal(second.values.price, 100);
  } finally { await view1.close(); await view2.close(); }
  assert.ok(first.calls.unsubscribed >= 1);
  assert.ok(second.calls.unsubscribed >= 1);
});

test('an own-commit polling event during reload does not leave a stale-version warning', async () => {
  const { client } = customerService(); const subscribers = []; const query = client.queryTable;
  client.subscribeTableEvents = (_id, opts) => { subscribers.push(opts); return () => {}; };
  client.queryTable = async (...args) => {
    const result = await query(...args);
    if (result.snapshotVersion > 1) subscribers.at(-1).onEvent({ type: 'version_changed', tableId: 'orders', version: result.snapshotVersion, previousVersion: 1 });
    return result;
  };
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en' });
  try {
    await edit(view.element, 'Quote: 100', '125');
    await click(namedButton(view.element, 'Approve and save'));
    assert.ok(cell(view.element, 'Quote: 125'));
    assert.doesNotMatch(view.element.textContent, /The table changed/);
    await act(async () => subscribers.at(-1).onEvent({ type: 'version_changed', tableId: 'orders', version: 1, previousVersion: 2 }));
    assert.doesNotMatch(view.element.textContent, /The table changed/, 'an older polling response cannot mark the fresh snapshot stale');
  } finally { await view.close(); }
});

test('refresh retains a newer-version warning for an existing older proposal', async () => {
  const { client } = customerService(); const subscribers = []; const table = client.getTable; const query = client.queryTable;
  let externalVersion = 1;
  client.getTable = async (...args) => ({ ...await table(...args), version: externalVersion });
  client.queryTable = async (...args) => ({ ...await query(...args), snapshotVersion: externalVersion });
  client.subscribeTableEvents = (_id, opts) => { subscribers.push(opts); return () => {}; };
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en' });
  try {
    await edit(view.element, 'Quote: 100', '125');
    externalVersion = 2;
    await act(async () => subscribers.at(-1).onEvent({ type: 'version_changed', tableId: 'orders', version: 2, previousVersion: 1 }));
    assert.match(view.element.textContent, /The table changed/);
    await click(namedButton(view.element, 'Refresh'));
    assert.match(view.element.textContent, /The table changed/, 'a fresh grid does not update the existing proposal base version');
    await click(namedButton(view.element.querySelector('.aitable-preview'), 'Cancel'));
    assert.doesNotMatch(view.element.textContent, /The table changed/);
  } finally { await view.close(); }
});

test('native typed cell edit shows service diff and only reports a confirmed receipt', async () => {
  const { client, calls, values } = customerService(); const receipts = [];
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en', onCommitted: (receipt) => receipts.push(receipt) });
  try {
    await edit(view.element, 'Quote: 100', '125');
    assert.equal(calls.creates[0].input.changes[0].value, 125);
    assert.equal(calls.creates[0].input.baseVersion, 1);
    assert.equal(values.price, 100, 'unsaved proposal cannot change the stored value');
    assert.equal(receipts.length, 0);
    assert.match(view.element.querySelector('.aitable-diff').textContent, /100125/);
    await click(namedButton(view.element, 'Approve and save'));
    assert.equal(values.price, 125);
    assert.equal(receipts.length, 1);
    assert.equal(receipts[0].transactionId, 'tx-1');
    assert.deepEqual(calls.reviews[0].input, { decision: 'approve', revision: 1, contentDigest: 'digest-1' });
    assert.ok(cell(view.element, 'Quote: 125'));
    assert.match(view.element.textContent, /Saved to your service/);
  } finally { await view.close(); }
});

test('false, null and empty text have distinct edit values', async () => {
  const { client, calls, values } = customerService();
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en' });
  try {
    await edit(view.element, 'Enabled: false', 'true');
    assert.equal(calls.creates[0].input.changes[0].value, true);
    await click(namedButton(view.element, 'Approve and save'));
    await edit(view.element, 'Enabled: true', 'false');
    assert.equal(calls.creates[1].input.changes[0].value, false);
    await click(namedButton(view.element, 'Approve and save'));
    const note = cell(view.element, 'Note: null');
    await act(async () => note.dispatchEvent(new window.MouseEvent('dblclick', { bubbles: true })));
    const input = view.element.querySelector('[aria-label="Edit cell"]');
    await act(async () => {
      Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(input, 'x');
      input.dispatchEvent(new window.Event('input', { bubbles: true }));
    });
    await act(async () => {
      Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(input, '');
      input.dispatchEvent(new window.Event('input', { bubbles: true }));
    });
    await click(namedButton(view.element, 'Preview change'));
    assert.equal(calls.creates[2].input.changes[0].value, '');
    await click(namedButton(view.element, 'Approve and save'));
    await act(async () => cell(view.element, 'Note: ').dispatchEvent(new window.MouseEvent('dblclick', { bubbles: true })));
    await click(namedButton(view.element, 'Set to null'));
    assert.equal(calls.creates[3].input.changes[0].value, null);
    await click(namedButton(view.element, 'Approve and save'));
    assert.deepEqual(values, { price: 100, enabled: false, note: null });
  } finally { await view.close(); }
});

test('invalid numbers cannot produce a proposal', async () => {
  const { client, calls } = customerService();
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en' });
  try {
    await edit(view.element, 'Quote: 100', '12abc'); assert.equal(calls.creates.length, 0); assert.match(view.element.textContent, /VALIDATION_FAILED/);
    await edit(view.element, 'Quote: 100', '0.1234567890123456789'); assert.equal(calls.creates.length, 0, 'precision loss cannot silently change a number');
  }
  finally { await view.close(); }
});

test('a lost proposal response reuses the same creation key and a failed diff load can recover', async () => {
  const { client, calls } = customerService(); const create = client.createChangeSet, diff = client.getChangeSetDiff;
  let loseCreate = true, failDiff = true;
  client.createChangeSet = async (...args) => { const proposal = await create(...args); if (loseCreate) { loseCreate = false; throw Object.assign(new Error('Response lost'), { code: 'SERVICE_UNAVAILABLE' }); } return proposal; };
  client.getChangeSetDiff = async (...args) => { if (failDiff) { failDiff = false; throw Object.assign(new Error('Diff unavailable'), { code: 'SERVICE_UNAVAILABLE' }); } return diff(...args); };
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en' });
  try {
    await edit(view.element, 'Quote: 100', '140');
    await click(namedButton(view.element, 'Retry'));
    assert.equal(calls.creates.length, 2);
    assert.equal(calls.creates[0].opts.idempotencyKey, calls.creates[1].opts.idempotencyKey);
    await click(namedButton(view.element.querySelector('.aitable-preview'), 'Retry'));
    assert.ok(view.element.querySelector('.aitable-diff'));
    await click(namedButton(view.element, 'Approve and save'));
    assert.ok(cell(view.element, 'Quote: 140'));
  } finally { await view.close(); }
});

test('expired engine authentication hides prior data and delegates to the host', async () => {
  const { client } = customerService(); const errors = [];
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en', onError: (error) => errors.push(error) });
  try {
    assert.ok(cell(view.element, 'Quote: 100'));
    client.getTable = async () => { throw Object.assign(new Error('Sign in with the customer application'), { code: 'UNAUTHENTICATED' }); };
    await click(namedButton(view.element, 'Refresh'));
    assert.equal(view.element.querySelector('[role=gridcell]'), null);
    assert.equal(errors[0].code, 'UNAUTHENTICATED');
    assert.match(view.element.textContent, /Unavailable/);
    assert.equal(window.location.origin, 'http://customer.local');
  } finally { await view.close(); }
});

test('lost commit receipt retries the same key and produces one callback', async () => {
  const { client, calls } = customerService({ loseReceipt: true }); const receipts = [];
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en', onCommitted: (receipt) => receipts.push(receipt) });
  try {
    await edit(view.element, 'Quote: 100', '120');
    await click(namedButton(view.element, 'Approve and save'));
    assert.equal(receipts.length, 0);
    await click(namedButton(view.element, 'Approve and save'));
    assert.equal(receipts.length, 1);
    assert.equal(calls.commits.length, 2);
    assert.equal(calls.commits[0].opts.idempotencyKey, calls.commits[1].opts.idempotencyKey);
    assert.equal(calls.reviews.length, 1);
  } finally { await view.close(); }
});

test('capability-limited table remains read only and grid supports keyboard selection', async () => {
  const { client, calls } = customerService({ capabilities: { canCreateChangeSet: false, canReadHistory: false } }); const selections = [];
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en', features: { importExcel: true }, onSelectionChange: (event) => selections.push(event) });
  try {
    const first = cell(view.element, 'Quote: 100');
    await act(async () => first.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true })));
    assert.equal(view.element.querySelector('[aria-label="Edit cell"]'), null);
    await act(async () => first.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true })));
    assert.deepEqual(selections.at(-1), { rowIds: ['supplier-1'], columnKeys: ['enabled'] });
    assert.equal(document.activeElement, cell(view.element, 'Enabled: false'));
    assert.equal(calls.creates.length, 0);
    assert.match(view.element.textContent, /Read only/);
    assert.equal(namedButton(view.element, 'History'), undefined);
    assert.doesNotMatch(view.element.textContent, /Import/);
  } finally { await view.close(); }
});

test('switching table aborts old requests and never shows their late data', async () => {
  const { client } = customerService(); let finishOld; let oldSignal;
  const query = client.queryTable;
  client.queryTable = (id, input, opts) => id === 'old' ? new Promise((resolve) => { finishOld = resolve; oldSignal = opts.signal; }) : query(id, input, opts);
  const ready = [];
  const view = await mount(AITable, { client, tableId: 'old', locale: 'en', onReady: (event) => ready.push(event.tableId) });
  try {
    await view.update({ client, tableId: 'new', locale: 'en', onReady: (event) => ready.push(event.tableId) });
    assert.equal(oldSignal.aborted, true);
    await act(async () => finishOld({ snapshotVersion: 1, rows: [{ id: 'secret', cells: { price: 999 } }], nextCursor: null }));
    assert.doesNotMatch(view.element.textContent, /999/);
    assert.deepEqual(ready, ['new']);
  } finally { await view.close(); }
});

test('server diff pagination must finish before confirmation and conflicts do not retry', async () => {
  const { client, calls } = customerService();
  const proposal = await client.createChangeSet('orders', { baseVersion: 1, changes: [{ kind: 'setCell', rowId: 'supplier-1', columnKey: 'price', value: 110 }] }, { idempotencyKey: 'proposal' });
  client.getChangeSetDiff = async (_id, input) => ({ items: [{ rowId: 'supplier-1', columnKey: input.cursor ? 'enabled' : 'price', before: 100, after: 110 }], total: 2, nextCursor: input.cursor ? null : 'diff-page-2' });
  client.commitChangeSet = async () => { throw Object.assign(new Error('Version changed'), { code: 'VERSION_CONFLICT', retryable: false }); };
  const conflicts = [];
  const view = await mount(ChangeSetPreview, { client, tableId: 'orders', changeSetId: proposal.changeSetId, locale: 'en', onConflict: (error) => conflicts.push(error) });
  try {
    assert.equal(namedButton(view.element, 'Approve and save').disabled, true);
    await click(namedButton(view.element, 'Load more'));
    assert.equal(namedButton(view.element, 'Approve and save').disabled, false);
    await click(namedButton(view.element, 'Approve and save'));
    assert.equal(conflicts.length, 1);
    assert.equal(namedButton(view.element, 'Approve and save').disabled, true);
    assert.equal(calls.reviews.length, 1);
  } finally { await view.close(); }
});

test('Agent completes without committing, escapes text, and rejects unrelated proposal IDs', async () => {
  const { client, calls } = customerService(); const opened = [], errors = [];
  const proposal = await client.createChangeSet('another-table', { baseVersion: 1, changes: [] }, { idempotencyKey: 'foreign' });
  const agent = {
    async start(input) { assert.equal(input.tableId, 'orders'); assert.equal('rows' in input, false); return { runId: 'run-1', conversationId: 'conversation-1' }; },
    async *events() { yield { eventId: '1', runId: 'run-1', type: 'text_delta', text: '<img src=x onerror=alert(1)>' }; yield { eventId: '2', runId: 'run-1', type: 'proposal', changeSetId: proposal.changeSetId }; yield { eventId: '3', runId: 'run-1', type: 'completed' }; },
    async get() { return { runId: 'run-1', status: 'completed', changeSetIds: [proposal.changeSetId] }; }, async cancel() { return { status: 'finished' }; },
  };
  const view = await mount(AgentPanel, { client, agent, tableId: 'orders', snapshotVersion: 1, locale: 'en', onProposalCreated: (p) => opened.push(p), onError: (e) => errors.push(e) });
  try {
    const input = view.element.querySelector('textarea');
    await act(async () => { Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(input, 'Increase quotes'); input.dispatchEvent(new window.Event('input', { bubbles: true })); });
    await click(namedButton(view.element, 'Send'));
    assert.match(view.element.textContent, /Proposals still need confirmation/);
    assert.equal(view.element.querySelector('img'), null);
    assert.equal(calls.commits.length, 0);
    await click(namedButton(view.element, `Review proposal ${proposal.changeSetId}`));
    assert.equal(opened.length, 0);
    assert.equal(errors[0].code, 'PROTOCOL_ERROR');
  } finally { await view.close(); }
});

test('interrupted Agent resumes after its event cursor and deduplicates replayed events', async () => {
  const { client, calls } = customerService(); const cursors = []; let streams = 0;
  const agent = {
    async start() { return { runId: 'recover-1', conversationId: 'conversation-1' }; },
    async *events(_runId, opts) {
      cursors.push(opts.after); streams += 1;
      yield { runId: 'recover-1', eventId: '1', type: 'text_delta', text: 'Only once' };
      if (streams === 1) throw Object.assign(new Error('Disconnected'), { code: 'network_error', retryable: true });
      yield { runId: 'recover-1', eventId: '2', type: 'completed' };
    },
    async get() { return { runId: 'recover-1', status: 'running', changeSetIds: [] }; },
    async cancel() { return { status: 'cancel_requested' }; },
  };
  const view = await mount(AgentPanel, { client, agent, tableId: 'orders', snapshotVersion: 1, locale: 'en' });
  try {
    const input = view.element.querySelector('textarea');
    await act(async () => { Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(input, 'Run'); input.dispatchEvent(new window.Event('input', { bubbles: true })); });
    await click(namedButton(view.element, 'Send'));
    assert.match(view.element.textContent, /Connection interrupted/);
    await click(namedButton(view.element, 'Recover run'));
    assert.deepEqual(cursors, [undefined, '1']);
    assert.equal(view.element.querySelector('.aitable-agent-text').textContent, 'Only once');
    assert.match(view.element.textContent, /Agent finished/);
    assert.equal(calls.commits.length, 0);
  } finally { await view.close(); }
});

test('Agent cancellation is explicit and unmounting only aborts the local stream', async () => {
  const { client } = customerService(); let cancelled = 0, signal;
  const agent = {
    async start() { return { runId: 'cancel-1', conversationId: 'conversation-1' }; },
    async *events(_id, opts) { signal = opts.signal; await new Promise((resolve) => opts.signal.addEventListener('abort', resolve, { once: true })); },
    async get() { return { runId: 'cancel-1', status: 'cancelled', changeSetIds: [] }; },
    async cancel() { cancelled += 1; return { status: 'finished' }; },
  };
  const view = await mount(AgentPanel, { client, agent, tableId: 'orders', snapshotVersion: 1, locale: 'en' });
  const input = view.element.querySelector('textarea');
  await act(async () => { Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(input, 'Run'); input.dispatchEvent(new window.Event('input', { bubbles: true })); });
  await click(namedButton(view.element, 'Send'));
  assert.equal(cancelled, 0);
  await click(namedButton(view.element, 'Cancel'));
  assert.equal(cancelled, 1);
  assert.match(view.element.textContent, /Agent cancelled/);
  await view.close();
  assert.equal(signal.aborted, true);
  assert.equal(cancelled, 1, 'unmount must not cancel a server task again');
});
