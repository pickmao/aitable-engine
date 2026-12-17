import assert from 'node:assert/strict';
import test from 'node:test';
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://customer.local/' });
globalThis.window = dom.window; globalThis.document = dom.window.document;
Object.defineProperty(globalThis, 'navigator', { value: dom.window.navigator, configurable: true });
globalThis.HTMLElement = dom.window.HTMLElement; globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const { default: React, act } = await import('react');
const { createRoot } = await import('react-dom/client');
const { AITable } = await import('../index.js');
const { CreateTableDialog } = await import('../CreateTableDialog.js');
const { AITableError } = await import('@aitable/client');
const h = React.createElement;
async function mount(Component, props) {
  const element = document.createElement('div'); document.body.append(element);
  const root = createRoot(element);
  await act(async () => root.render(h(Component, props)));
  return { element, async update(next) { await act(async () => root.render(h(Component, next))); }, async close() { await act(async () => root.unmount()); element.remove(); } };
}
const button = (element, text) => [...element.querySelectorAll('button')].find((node) => node.textContent === text);
async function click(element) { assert.ok(element); await act(async () => element.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))); }
async function submit(element) { await act(async () => element.querySelector('form').dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }))); }

test('new-table retry keeps one ID and payload, normalizes errors, and recovers a lost creation response', async () => {
  const requests = [], created = [], errors = []; let saved;
  const client = {
    async createTable(input, options) {
      requests.push({ input, key: options.idempotencyKey });
      if (requests.length === 1) throw new Error('Disconnected before sending');
      saved = { tableId: input.tableId, name: input.table.meta.name, version: 1, rowCount: 0, columns: input.table.columns };
      throw new AITableError({ code: 'SERVICE_UNAVAILABLE', message: 'Creation receipt lost', retryable: true });
    },
    async getTable() { if (saved) return saved; throw new Error('Not found'); },
  };
  const view = await mount(CreateTableDialog, { client, locale: 'en', onClose() {}, onCreated: id => created.push(id), onError: error => errors.push(error) });
  try {
    await submit(view.element);
    assert.ok(errors[0] instanceof AITableError);
    assert.equal(view.element.querySelector('input').disabled, true, 'a retry cannot change an in-flight creation payload');
    await submit(view.element);
    assert.deepEqual(requests[1], requests[0]);
    assert.deepEqual(created, [requests[0].input.tableId]);
    assert.equal(requests[0].input.table.columns[0].type, 'text');
    assert.deepEqual(requests[0].input.table.rows, []);
  } finally { await view.close(); }
});

test('new-table completion from an unmounted customer cannot switch the active table', async () => {
  let finish, request, observedSignal; const created = [];
  const client = { createTable(input, options) { request = input; observedSignal = options.signal; return new Promise(resolve => { finish = resolve; }); } };
  const view = await mount(CreateTableDialog, { client, locale: 'en', onClose() {}, onCreated: id => created.push(id) });
  await submit(view.element); await view.close();
  assert.equal(observedSignal.aborted, true);
  await act(async () => finish({ tableId: request.tableId }));
  assert.deepEqual(created, []);
});

function shellClient() {
  const tables = new Map([['orders', { tableId: 'orders', name: 'Orders', version: 1, rowCount: 0, columns: [{ key: 'name', title: 'Name', type: 'text' }], capabilities: {} }]]);
  let reads = 0;
  return {
    tables, get reads() { return reads; },
    async getCapabilities() { return { features: { importXlsx: true } }; },
    async getTable(id) { return tables.get(id); },
    async queryTable() { return { snapshotVersion: 1, rows: [], nextCursor: null }; },
    async listTables() { reads++; return { items: [...tables.values()], total: tables.size }; },
    async createTable(input) { tables.set(input.tableId, { tableId: input.tableId, name: input.table.meta.name, version: 1, rowCount: 0, columns: input.table.columns, capabilities: {} }); return { tableId: input.tableId }; },
  };
}

test('shell creates through the customer client, refreshes its catalog, and switches the top tab', async () => {
  const client = shellClient(), selected = [];
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en', onTableChange: id => selected.push(id) });
  try {
    await click(button(view.element, 'Create table'));
    assert.equal(view.element.querySelector('[role=dialog] input'), document.activeElement);
    await submit(view.element);
    assert.equal(selected.length, 1);
    assert.ok(client.tables.has(selected[0]));
    assert.ok(client.reads >= 2);
    assert.equal(view.element.querySelector('.aitable-root').dataset.tableId, selected[0]);
    assert.equal(view.element.querySelector('.aitable-open-tabs [aria-selected=true]').textContent, 'Untitled table');
    assert.equal(view.element.querySelector('[role=dialog]'), null);
    await view.update({ client, tableId: 'orders', locale: 'en', mode: 'view' });
    assert.equal(button(view.element, 'Create table').disabled, true);
  } finally { await view.close(); }
});

test('hiding and reopening the Agent preserves the current conversation draft', async () => {
  const client = shellClient();
  const agent = { async startRun() { throw new Error('Unexpected request'); } };
  const view = await mount(AITable, { client, agent, tableId: 'orders', locale: 'en' });
  try {
    const textarea = view.element.querySelector('.aitable-agent-input');
    await act(async () => { Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(textarea, 'My unsent request'); textarea.dispatchEvent(new window.Event('input', { bubbles: true })); });
    await click(button(view.element, 'Hide AI assistant'));
    assert.equal(view.element.querySelector('.aitable-agent-container').hidden, true);
    await click(button(view.element, 'Show AI assistant'));
    assert.equal(view.element.querySelector('.aitable-agent-input').value, 'My unsent request');
  } finally { await view.close(); }
});

test('a narrow component with hidden toolbars keeps its table directory reachable', async () => {
  const original = window.HTMLElement.prototype.getBoundingClientRect;
  window.HTMLElement.prototype.getBoundingClientRect = function () { return this.classList.contains('aitable-host') ? { x:0, y:0, width:800, height:640, top:0, left:0, right:800, bottom:640 } : original.call(this); };
  let view;
  try {
    view = await mount(AITable, { client: shellClient(), tableId:'orders', locale:'en', features:{toolbar:false} });
    const navigation = view.element.querySelector('.aitable-table-navigation');
    assert.equal(navigation.hidden,false);
    assert.equal(navigation.dataset.collapsible,'false');
    assert.equal(view.element.querySelector('.aitable-appbar'),null);
    assert.ok(navigation.querySelector('[data-table-target="orders"]'));
  } finally { await view?.close(); window.HTMLElement.prototype.getBoundingClientRect = original; }
});
