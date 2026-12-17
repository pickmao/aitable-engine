import assert from 'node:assert/strict';
import test from 'node:test';
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://customer.local/' });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
Object.defineProperty(globalThis, 'navigator', { value: dom.window.navigator, configurable: true });
globalThis.HTMLElement = dom.window.HTMLElement;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const { default: React, act } = await import('react');
const { createRoot } = await import('react-dom/client');
const { ExcelDialog } = await import('../ExcelDialog.js');
const { AITable } = await import('../index.js');
const h = React.createElement;

function preview(name, value, sheets = [{ name }]) {
  return {
    sheets,
    table: {
      meta: { version: 'tablespec.v2', name },
      columns: [{ id: 'column-value', key: 'value', title: name, type: 'text' }],
      columnOrder: ['column-value'], rows: [{ id: 'row-first', cells: { value } }], version: 1,
    },
    warnings: [],
  };
}
const file = (name = 'customer.xlsx', size = 2) => ({ name, size, async arrayBuffer() { return new Uint8Array([0x50, 0x4b]).buffer; } });
async function mount(Component, props) {
  const element = document.createElement('div'); document.body.append(element);
  const root = createRoot(element);
  await act(async () => root.render(h(Component, props)));
  return { element, async update(next) { await act(async () => root.render(h(Component, next))); }, async close() { await act(async () => root.unmount()); element.remove(); } };
}
const button = (element, text) => [...element.querySelectorAll('button')].find((node) => node.textContent === text);
async function click(element) { assert.ok(element, 'Expected button'); await act(async () => element.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))); }
async function choose(element, nextFile) {
  const input = element.querySelector('input[type=file]'); assert.ok(input);
  Object.defineProperty(input, 'files', { configurable: true, value: [nextFile] });
  await act(async () => input.dispatchEvent(new window.Event('change', { bubbles: true })));
}
async function change(element, value) {
  assert.ok(element, 'Expected editable input');
  const select = element.tagName === 'SELECT';
  await act(async () => {
    Object.getOwnPropertyDescriptor(select ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype, 'value').set.call(element, value);
    element.dispatchEvent(new window.Event(select ? 'change' : 'input', { bubbles: true }));
  });
}

test('Excel preview and errors cannot be displayed or created through a different customer client', async () => {
  const calls = { firstCreates: 0, secondCreates: 0 }, errors = [];
  const first = {
    async previewExcel() { return preview('Private first worksheet', 'First customer confidential value'); },
    async createTable() { calls.firstCreates++; throw new Error('Private first customer validation detail'); },
  };
  const second = {
    async previewExcel() { return preview('Second worksheet', 'Second customer value'); },
    async createTable() { calls.secondCreates++; return { tableId: 'second' }; },
  };
  const props = { client: first, locale: 'en', onCreated() {}, onClose() {}, onError: (error) => errors.push(error) };
  const view = await mount(ExcelDialog, props);
  try {
    await choose(view.element, file('first-private.xlsx'));
    assert.match(view.element.textContent, /First customer confidential value/);
    await click(button(view.element, 'Create table from preview'));
    assert.match(view.element.querySelector('[role=alert]').textContent, /Private first customer validation detail/);
    await view.update({ ...props, client: second });
    assert.doesNotMatch(view.element.textContent, /First customer|Private first/);
    assert.equal(view.element.querySelector('[role=alert]'), null);
    assert.equal(view.element.querySelector('.aitable-excel-preview'), null);
    assert.equal(button(view.element, 'Create table from preview'), undefined);
    assert.equal(calls.secondCreates, 0, 'there is no previous-client create action');
    assert.equal(calls.firstCreates, 1);
    assert.equal(errors.length, 1);
  } finally { await view.close(); }
});

test('a late Excel upload result from client A cannot replace client B preview or create payload', async () => {
  let resolveFirst;
  const creates = [], created = [];
  const first = { previewExcel: () => new Promise((resolve) => { resolveFirst = resolve; }), async createTable() { throw new Error('Previous customer must not receive a create'); } };
  const secondPreview = preview('Second customer worksheet', 'Second customer row');
  const second = { async previewExcel() { return secondPreview; }, async createTable(input) { creates.push(input); return { tableId: input.tableId }; } };
  const props = { client: first, locale: 'en', onClose() {}, onCreated: (id) => created.push(id) };
  const view = await mount(ExcelDialog, props);
  try {
    await choose(view.element, file('first.xlsx'));
    await view.update({ ...props, client: second });
    await choose(view.element, file('second.xlsx'));
    assert.match(view.element.textContent, /Second customer row/);
    await act(async () => resolveFirst(preview('Private old worksheet', 'Private old row')));
    assert.doesNotMatch(view.element.textContent, /Private old/);
    assert.match(view.element.textContent, /Second customer row/);
    await change(view.element.querySelector('[aria-label="New table ID"]'), 'second-orders');
    await click(button(view.element, 'Create table from preview'));
    assert.deepEqual(creates, [{ tableId: 'second-orders', table: secondPreview.table }]);
    assert.deepEqual(created, ['second-orders']);
  } finally { await view.close(); }
});

test('worksheet selection re-previews the upload and creates only the explicitly confirmed sheet', async () => {
  const sheets = [{ name: 'Orders' }, { name: 'Inventory' }], uploads = [], creates = [], created = [];
  const orders = preview('Orders', 'order-1001', sheets), inventory = preview('Inventory', 'stock-2001', sheets);
  const client = {
    async previewExcel(input, options) { uploads.push({ input, options }); return input.sheetName === 'Inventory' ? inventory : orders; },
    async createTable(input, options) { creates.push({ input, options }); return { tableId: input.tableId }; },
  };
  const view = await mount(ExcelDialog, { client, locale: 'en', onClose() {}, onCreated: (id) => created.push(id) });
  try {
    await choose(view.element, file('customer-orders.xlsx'));
    assert.deepEqual(uploads[0].input, { filename: 'customer-orders.xlsx', contentBase64: 'UEs=' });
    assert.match(view.element.textContent, /order-1001/);
    assert.equal(creates.length, 0, 'file preview never creates a table');
    await change(view.element.querySelector('[aria-label=Worksheet]'), 'Inventory');
    assert.deepEqual(uploads[1].input, { filename: 'customer-orders.xlsx', contentBase64: 'UEs=', sheetName: 'Inventory' });
    assert.match(view.element.textContent, /stock-2001/);
    assert.doesNotMatch(view.element.querySelector('.aitable-excel-preview').textContent, /order-1001/);
    assert.equal(creates.length, 0, 'worksheet selection never creates a table');
    await change(view.element.querySelector('[aria-label="New table ID"]'), '  imported-inventory  ');
    await click(button(view.element, 'Create table from preview'));
    assert.deepEqual(creates[0].input, { tableId: 'imported-inventory', table: inventory.table });
    assert.equal(creates[0].options.signal.aborted, false);
    assert.deepEqual(created, ['imported-inventory']);
  } finally { await view.close(); }
});

test('invalid Excel files fail locally and client changes clear those errors', async () => {
  let uploads = 0;
  const first = { async previewExcel() { uploads++; throw new Error('Invalid files cannot reach the service'); } };
  const second = { async previewExcel() { uploads++; return preview('Second', 'value'); } };
  const props = { client: first, locale: 'en', onClose() {}, onCreated() {} };
  const view = await mount(ExcelDialog, props);
  try {
    await choose(view.element, file('not-a-workbook.txt'));
    assert.match(view.element.querySelector('[role=alert]').textContent, /\.xlsx file up to 5MB/);
    await choose(view.element, file('oversized.xlsx', 5 * 1024 * 1024 + 1));
    assert.equal(uploads, 0);
    assert.equal(button(view.element, 'Create table from preview'), undefined);
    await view.update({ ...props, client: second });
    assert.equal(view.element.querySelector('[role=alert]'), null);
    assert.equal(uploads, 0);
  } finally { await view.close(); }
});

test('view mode hides Excel import and removes an open import dialog even when the service allows import', async () => {
  const table = preview('Existing orders', 'existing-order').table;
  const client = {
    async getCapabilities() { return { protocolVersion: '1.0', features: { snapshot: true, importXlsx: true, exportXlsx: true } }; },
    async getTable(tableId) { return { tableId, name: table.meta.name, version: 1, columns: table.columns, rowCount: 1, capabilities: { canCreateChangeSet: true } }; },
    async getTableSnapshot(tableId) { return { tableId, workspaceId: 'customer', snapshotVersion: 1, table }; },
  };
  const props = { client, tableId: 'orders', locale: 'en', mode: 'view', features: { navigation: false, history: false } };
  const view = await mount(AITable, props);
  try {
    assert.equal(button(view.element, 'Import Excel'), undefined);
    assert.ok(button(view.element, 'Export Excel'), 'read-only mode retains permitted export');
    await view.update({ ...props, mode: 'edit' });
    await click(button(view.element, 'Import Excel'));
    assert.ok(view.element.querySelector('[role=dialog][aria-label="Import Excel"]'));
    await view.update(props);
    assert.equal(view.element.querySelector('[role=dialog][aria-label="Import Excel"]'), null);
    assert.equal(button(view.element, 'Import Excel'), undefined);
  } finally { await view.close(); }
});

test('creating a table from Excel refreshes its authorized directory and preserves existing favorites', async () => {
  const existing = preview('Existing orders', 'order-1001').table;
  const imported = preview('Imported inventory', 'stock-2001');
  const tables = new Map([['orders', existing]]), changes = [];
  let catalogReads = 0;
  const describe = (tableId) => {
    const table = tables.get(tableId); assert.ok(table, 'Expected registered table');
    return { tableId, name: table.meta.name, version: table.version, columns: table.columns, rowCount: table.rows.length, capabilities: { canCreateChangeSet: true } };
  };
  const client = {
    async getCapabilities() { return { protocolVersion: '1.0', features: { snapshot: true, importXlsx: true } }; },
    async listTables() { catalogReads++; return { items: [...tables.keys()].map(describe), total: tables.size }; },
    async getTable(tableId) { return describe(tableId); },
    async getTableSnapshot(tableId) { const table = tables.get(tableId); return { tableId, workspaceId: 'customer', snapshotVersion: table.version, table }; },
    async previewExcel() { return imported; },
    async createTable(input) { tables.set(input.tableId, structuredClone(input.table)); return describe(input.tableId); },
  };
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en', mode: 'edit', onTableChange: (id) => changes.push(id) });
  try {
    await click(view.element.querySelector('[data-navigation-section=all] [data-table-target="orders"] + button'));
    assert.match(view.element.querySelector('[data-navigation-section=favorites]').textContent, /Existing orders/);
    await click(button(view.element, 'Import Excel'));
    await choose(view.element, file('inventory.xlsx'));
    await change(view.element.querySelector('[aria-label="New table ID"]'), 'imported-inventory');
    await click(button(view.element, 'Create table from preview'));
    assert.ok(catalogReads >= 2, 'a successful import reloads the authorized table directory');
    assert.ok(view.element.querySelector('[data-navigation-section=all] [data-table-target="imported-inventory"]'));
    assert.match(view.element.querySelector('[data-navigation-section=favorites]').textContent, /Existing orders/);
    assert.equal(view.element.querySelector('[data-testid=aitable-root]').dataset.tableId, 'imported-inventory');
    assert.match(view.element.querySelector('[role=grid]').textContent, /stock-2001/);
    assert.equal(view.element.querySelector('[role=dialog][aria-label="Import Excel"]'), null);
    assert.deepEqual(changes, ['imported-inventory']);
  } finally { await view.close(); }
});
