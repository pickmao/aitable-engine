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
const { GridWorkbench } = await import('../GridWorkbench.js');
const { default: TableNavigation } = await import('../TableNavigation.js');
const { AITable } = await import('../index.js');
const h = React.createElement;

const fixture = () => ({
  meta: { version: 'tablespec.v2', name: 'Customer orders' }, version: 7,
  columns: [
    { id: 'column-price', key: 'price', title: 'Price', type: 'number' },
    { id: 'column-quantity', key: 'quantity', title: 'Quantity', type: 'number' },
    { id: 'column-name', key: 'name', title: 'Name', type: 'text' },
  ],
  columnOrder: ['column-price', 'column-quantity', 'column-name'],
  rows: [
    { id: 'record-alpha', cells: { price: 10, quantity: 2, name: 'Alpha' } },
    { id: 'record-bravo', cells: { price: 30, quantity: 4, name: 'Bravo' } },
  ],
});
const labels = { edit: 'Edit cell', save: 'Preview change', clear: 'Set to null', cancel: 'Cancel', null: 'null', empty: 'This table has no rows.' };
async function mount(Component, props) {
  const element = document.createElement('div'); document.body.append(element);
  const root = createRoot(element);
  await act(async () => root.render(h(Component, props)));
  return { element, async update(next) { await act(async () => root.render(h(Component, next))); }, async close() { await act(async () => root.unmount()); element.remove(); } };
}
function gridProps(overrides = {}) {
  const calls = [];
  const props = { table: fixture(), tableId: 'orders', locale: 'en', editable: true, busy: false, labels,
    parseValue(column, value) { return column.type === 'number' ? Number(value) : value; },
    displayValue(value) { return value == null ? 'null' : String(value); },
    async onOperations(operations, options) { calls.push({ operations, options }); return { ok: true, staged: true }; }, ...overrides };
  return { calls, props };
}
const button = (element, name) => [...element.querySelectorAll('button')].find((node) => node.textContent === name);
const named = (element, label) => element.querySelector(`[aria-label="${label}"]`);
const cell = (element, row, column) => element.querySelector(`[role="gridcell"][data-row-id="${row}"][data-column-key="${column}"]`);
async function click(element, init = {}) { assert.ok(element, 'Expected clickable element'); await act(async () => element.dispatchEvent(new window.MouseEvent('click', { bubbles: true, ...init }))); }
async function keydown(element, key, init = {}) { assert.ok(element, 'Expected keyboard target'); await act(async () => element.dispatchEvent(new window.KeyboardEvent('keydown', { key, bubbles: true, ...init }))); }
async function change(element, value) {
  assert.ok(element, 'Expected input');
  const select = element.tagName === 'SELECT';
  await act(async () => {
    Object.getOwnPropertyDescriptor(select ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype, 'value').set.call(element, value);
    element.dispatchEvent(new window.Event(select ? 'change' : 'input', { bubbles: true }));
  });
}
async function address(element, value) { const input = named(element, 'Go to cell or range'); await change(input, value); await keydown(input, 'Enter'); }
async function clipboard(element, kind, text) {
  const event = new window.Event(kind, { bubbles: true, cancelable: true });
  const captured = {};
  Object.defineProperty(event, 'clipboardData', { value: { types: ['text/plain'], getData: () => text, setData: (type, value) => { captured[type] = value; } } });
  await act(async () => element.dispatchEvent(event));
  return captured['text/plain'];
}

test('range selection copies TSV and stages typed paste against stable record IDs', async () => {
  const { calls, props } = gridProps();
  const view = await mount(GridWorkbench, props);
  try {
    await click(cell(view.element, 'record-alpha', 'price'));
    await click(cell(view.element, 'record-bravo', 'quantity'), { shiftKey: true });
    assert.equal(view.element.querySelectorAll('[role=gridcell][aria-selected=true]').length, 4);
    assert.equal(await clipboard(view.element.querySelector('.grid-viewport'), 'copy'), '10\t2\r\n30\t4');
    await clipboard(view.element.querySelector('.grid-viewport'), 'paste', '11\t3\n31\t5');
    assert.deepEqual(calls[0].operations, [{ op: 'batch_update', updates: [
      { target: { by: 'id', value: 'record-alpha' }, column_key: 'price', value: 11 },
      { target: { by: 'id', value: 'record-alpha' }, column_key: 'quantity', value: 3 },
      { target: { by: 'id', value: 'record-bravo' }, column_key: 'price', value: 31 },
      { target: { by: 'id', value: 'record-bravo' }, column_key: 'quantity', value: 5 },
    ] }]);
    assert.equal(props.table.rows[0].cells.price, 10);
    assert.match(view.element.textContent, /Change proposal ready\. Confirm it to save\./);
    assert.doesNotMatch(view.element.textContent, /Saved\. You can undo/);
  } finally { await view.close(); }
});

for (const input of ['9007199254740993', '0.1234567890123456789']) {
  test(`pasting ${input} into a numeric cell shows a precision error without creating a proposal`, async () => {
    const { calls, props } = gridProps();
    const view = await mount(GridWorkbench, props);
    try {
      await click(cell(view.element, 'record-alpha', 'price'));
      await clipboard(view.element.querySelector('.grid-viewport'), 'paste', input);
      assert.equal(calls.length, 0, 'a rounded value must never cross the proposal boundary');
      assert.match(view.element.querySelector('.cell-save-state').textContent, /precision|supported range|invalid number/i);
      assert.doesNotMatch(view.element.textContent, /Change proposal ready/);
      assert.equal(props.table.rows[0].cells.price, 10);
      assert.match(cell(view.element, 'record-alpha', 'price').textContent, /10/);
    } finally { await view.close(); }
  });
}

test('name box selects a rectangle and computes numeric selection statistics', async () => {
  const selections = [];
  const { props } = gridProps({ onSelectionChange: (selection) => selections.push(selection) });
  const view = await mount(GridWorkbench, props);
  try {
    await address(view.element, 'A1:B2');
    assert.equal(view.element.querySelectorAll('[role=gridcell][aria-selected=true]').length, 4);
    assert.deepEqual(selections.at(-1), { rowIds: ['record-alpha', 'record-bravo'], columnKeys: ['price', 'quantity'] });
    const stats = view.element.querySelector('[data-testid=selection-statistics]').textContent;
    assert.match(stats, /A1:B2.*4 cells selected/);
    assert.match(stats, /Sum: 46/);
    assert.match(stats, /Average: 11\.5/);
    assert.match(stats, /Numbers: 4/);
    await address(view.element, 'A99');
    assert.match(view.element.querySelector('[role=alert]').textContent, /outside the 2 visible rows/);
    assert.equal(view.element.querySelectorAll('[role=gridcell][aria-selected=true]').length, 4);
  } finally { await view.close(); }
});

test('formatting and merge controls generate proposals without optimistic persistence', async () => {
  const { calls, props } = gridProps();
  const view = await mount(GridWorkbench, props);
  try {
    await address(view.element, 'A1:B1');
    await click(button(view.element, 'Bold'));
    assert.deepEqual(calls[0].operations, [{ op: 'format_cells', cells: [
      { row_id: 'record-alpha', column_key: 'price' }, { row_id: 'record-alpha', column_key: 'quantity' },
    ], format: { fontWeight: 'bold' } }]);
    await click(button(view.element, 'Merge cells'));
    assert.deepEqual(calls[1].operations, [{ op: 'merge_cells', row_ids: ['record-alpha'], column_keys: ['price', 'quantity'] }]);
    assert.equal(cell(view.element, 'record-alpha', 'price').style.fontWeight, '');
    assert.equal(cell(view.element, 'record-alpha', 'price').colSpan, 1);
    assert.equal(props.table.merges, undefined);
  } finally { await view.close(); }
});

test('frozen rows and columns retain cell background colors while using sticky positioning', async () => {
  const table = fixture();
  table.view = { excel: { freezePane: { frozenRows: 1, frozenColumns: 1 } } };
  table.rows[0].format = { cellFormats: { price: { backgroundColor: '#ff0000' }, quantity: { backgroundColor: '#00ff00' } } };
  table.rows[1].format = { cellFormats: { price: { backgroundColor: '#0000ff' } } };
  const { calls, props } = gridProps({ table, scopeKey: 'frozen-cell-background-regression' });
  const view = await mount(GridWorkbench, props);
  try {
    for (const [row, column, expected] of [
      ['record-alpha', 'price', 'rgb(255, 0, 0)'],
      ['record-alpha', 'quantity', 'rgb(0, 255, 0)'],
      ['record-bravo', 'price', 'rgb(0, 0, 255)'],
    ]) {
      const target = cell(view.element, row, column);
      assert.equal(target.style.position, 'sticky');
      assert.equal(target.style.backgroundColor, expected, 'freezing must preserve the existing cell fill');
    }
    assert.equal(cell(view.element, 'record-alpha', 'name').style.backgroundColor, 'rgb(255, 255, 255)', 'unstyled frozen cells retain the opaque fallback');
    assert.equal(cell(view.element, 'record-bravo', 'quantity').style.position, '', 'cells beyond both frozen boundaries remain unfrozen');
    assert.equal(calls.length, 0, 'personal freezing does not create data proposals');
  } finally { await view.close(); }
});

test('keyboard resize controls stage column and row changes by stable identity', async () => {
  const { calls, props } = gridProps();
  const view = await mount(GridWorkbench, props);
  try {
    await keydown(view.element.querySelector('[data-resize-column-id="column-price"]'), 'ArrowRight', { shiftKey: true });
    await keydown(view.element.querySelector('[data-resize-row-id="record-bravo"]'), 'ArrowDown');
    assert.deepEqual(calls.map((call) => call.operations), [
      [{ op: 'resize_column', target: { by: 'id', value: 'column-price' }, width_px: 142 }],
      [{ op: 'resize_row', target: { by: 'id', value: 'record-bravo' }, height_px: 42 }],
    ]);
    assert.equal(props.table.columns[0].format, undefined);
    assert.equal(props.table.rows[1].format, undefined);
  } finally { await view.close(); }
});

test('ArrowRight and Tab skip covered merged cells and focus the next visible column', async () => {
  const table = fixture();
  table.merges = [{ id: 'merge-first-row', rowIds: ['record-alpha'], columnIds: ['column-price', 'column-quantity'], columnKeys: ['price', 'quantity'] }];
  const { calls, props } = gridProps({ table });
  const view = await mount(GridWorkbench, props);
  try {
    assert.equal(cell(view.element, 'record-alpha', 'quantity'), null, 'the covered B1 cell has no focusable DOM element');
    for (const key of ['ArrowRight', 'Tab']) {
      const anchor = cell(view.element, 'record-alpha', 'price');
      await click(anchor);
      await act(async () => anchor.focus());
      await keydown(anchor, key);
      assert.equal(document.activeElement?.dataset.columnKey, 'name', `${key} must move from merged A1:B1 to C1`);
      assert.equal(document.activeElement?.dataset.rowId, 'record-alpha');
      assert.deepEqual([...view.element.querySelectorAll('[role=gridcell][aria-selected=true]')].map((node) => node.dataset.columnKey), ['name']);
    }
    assert.equal(calls.length, 0);
  } finally { await view.close(); }
});

test('filters and sorts alter the view while edits retain the underlying record ID', async () => {
  const { calls, props } = gridProps();
  const view = await mount(GridWorkbench, props);
  try {
    await click(button(view.element, 'Filter and sort'));
    await click(button(view.element, 'Add sort'));
    await change(named(view.element, 'Sort column'), 'price');
    await click(button(view.element, 'Sort descending'));
    assert.equal(view.element.querySelector('[role=gridcell]').dataset.rowId, 'record-bravo');
    await address(view.element, 'A1');
    await clipboard(view.element.querySelector('.grid-viewport'), 'paste', '35');
    assert.deepEqual(calls[0].operations, [{ op: 'batch_update', updates: [{ target: { by: 'id', value: 'record-bravo' }, column_key: 'price', value: 35 }] }]);
    await click(button(view.element, 'Add filter'));
    await change(named(view.element, 'Filter column'), 'name');
    await change(named(view.element, 'Filter value'), 'Alpha');
    assert.equal(view.element.querySelectorAll('[role=gridcell]').length, 3);
    assert.equal(view.element.querySelector('[role=gridcell]').dataset.rowId, 'record-alpha');
    assert.equal(props.table.rows[0].id, 'record-alpha');
    assert.equal(calls.length, 1, 'view changes cannot call the write boundary');
  } finally { await view.close(); }
});

test('AITable loads full snapshots and commits a bulk edit only after explicit confirmation', async () => {
  const table = fixture(), calls = { snapshots: 0, creates: [], reviews: [], commits: [] }, proposals = new Map();
  const capabilities = { canCreateChangeSet: true, canReviewChangeSet: true, canCommitChangeSet: true };
  const client = {
    async getCapabilities() { return { protocolVersion: '1.0', features: { snapshot: true, gridOperations: true } }; },
    async getTable(tableId) { return { tableId, name: table.meta.name, version: table.version, columns: table.columns, rowCount: table.rows.length, capabilities }; },
    async getTableSnapshot(tableId) { calls.snapshots++; return { tableId, workspaceId: 'customer-workspace', snapshotVersion: table.version, table: structuredClone(table) }; },
    async queryTable() { throw new Error('Snapshot-enabled service must preserve full presentation data'); },
    async createChangeSet(tableId, input, options) {
      calls.creates.push({ tableId, input, options });
      const changeSetId = `proposal-${calls.creates.length}`;
      const proposal = { tableId, changeSetId, baseVersion: input.baseVersion, revision: 1, contentDigest: 'server-derived-digest', status: 'pending', input };
      proposals.set(changeSetId, proposal);
      return proposal;
    },
    async getChangeSet(id) { return proposals.get(id); },
    async getChangeSetDiff(id) {
      const updates = proposals.get(id).input.operations.flatMap((operation) => operation.updates || []);
      return { items: updates.map((update) => ({ rowId: update.target.value, columnKey: update.column_key, before: table.rows.find((row) => row.id === update.target.value).cells[update.column_key], after: update.value })), total: updates.length, nextCursor: null };
    },
    async reviewChangeSet(id, input) { calls.reviews.push({ id, input }); return { ...proposals.get(id), status: 'approved' }; },
    async commitChangeSet(id, input, options) {
      calls.commits.push({ id, input, options });
      const proposal = proposals.get(id);
      for (const operation of proposal.input.operations) for (const update of operation.updates || []) table.rows.find((row) => row.id === update.target.value).cells[update.column_key] = update.value;
      table.version++;
      return { tableId: proposal.tableId, changeSetId: id, transactionId: 'transaction-8', version: table.version, committedAt: '2026-10-20T10:00:00Z' };
    },
    async getHistory() { return { items: [], total: 0 }; },
    subscribeTableEvents() { return () => {}; },
  };
  const receipts = [];
  const view = await mount(AITable, { client, tableId: 'orders', locale: 'en', features: { navigation: false, history: false, agent: false }, onCommitted: (receipt) => receipts.push(receipt) });
  try {
    assert.equal(calls.snapshots, 1);
    await click(cell(view.element, 'record-alpha', 'price'));
    await click(cell(view.element, 'record-bravo', 'quantity'), { shiftKey: true });
    await clipboard(view.element.querySelector('.grid-viewport'), 'paste', '11\t3\n31\t5');
    assert.equal(calls.creates.length, 1);
    assert.equal(calls.creates[0].input.baseVersion, 7);
    assert.equal(calls.creates[0].input.operations[0].updates.length, 4);
    assert.ok(calls.creates[0].options.idempotencyKey);
    assert.equal(table.rows[0].cells.price, 10);
    assert.equal(calls.commits.length, 0);
    assert.equal(receipts.length, 0);
    assert.match(view.element.textContent, /Change proposal ready\. Confirm it to save\./);
    const pendingBold = button(view.element, 'Bold');
    assert.equal(pendingBold.disabled, true);
    await click(pendingBold);
    assert.equal(calls.creates.length, 1, 'another edit cannot replace the pending preview');
    await click(button(view.element.querySelector('.aitable-preview'), 'Approve and save'));
    assert.equal(calls.reviews.length, 1);
    assert.deepEqual(calls.reviews[0].input, { decision: 'approve', revision: 1, contentDigest: 'server-derived-digest' });
    assert.equal(calls.commits.length, 1);
    assert.equal(table.rows[0].cells.price, 11);
    assert.equal(table.rows[1].cells.quantity, 5);
    assert.equal(receipts[0].transactionId, 'transaction-8');
    assert.ok(calls.snapshots > 1);
    assert.match(cell(view.element, 'record-alpha', 'price').textContent, /11/);
    assert.match(view.element.textContent, /Saved to your service/);
    assert.doesNotMatch(view.element.textContent, /Change proposal ready|Confirm it to save/);
    assert.equal(view.element.querySelector('.cell-save-state').textContent, '');
    assert.equal(view.element.querySelector('.grid-edit-status').hidden, true);
  } finally { await view.close(); }
});

test('AITable gates redo by canRedo independently of undo permission', async () => {
  for (const canRedo of [false, true]) {
    const table = fixture();
    let redoCalls = 0;
    const client = {
      async getCapabilities() { return { protocolVersion: '1.0', features: { snapshot: true } }; },
      async getTable(tableId) { return { tableId, name: table.meta.name, version: table.version, columns: table.columns, rowCount: table.rows.length,
        capabilities: { canCreateChangeSet: true, canUndo: true, canRedo } }; },
      async getTableSnapshot(tableId) { return { tableId, workspaceId: 'customer', snapshotVersion: table.version, table }; },
      async createRedoProposal() { redoCalls++; throw new Error('The disabled redo action must never call the service'); },
    };
    const view = await mount(AITable, { client, tableId: 'orders', locale: 'en', features: { navigation: false, history: false } });
    try {
      const redo = button(view.element, 'Redo'); assert.ok(redo);
      assert.equal(redo.disabled, !canRedo);
      if (!canRedo) await click(redo);
      assert.equal(redoCalls, 0);
    } finally { await view.close(); }
  }
});

test('table navigation pages the authorized catalog and isolates names and favorites by client', async () => {
  const requests = [], selected = [];
  const firstItems = Array.from({ length: 100 }, (_, index) => ({ tableId: `a-${index}`, name: `Customer A ${index}`, description: index === 0 ? 'Inventory source' : '' }));
  const first = { async listTables(input) { requests.push(input); return { items: input.offset ? [{ tableId: 'a-100', name: 'Customer A 100' }] : firstItems, total: 101 }; } };
  const second = { async listTables() { return { items: [{ tableId: 'b-orders', name: 'Customer B orders' }], total: 1 }; } };
  const props = { client: first, tableId: 'a-0', locale: 'en', onSelect: (id) => selected.push(id) };
  const view = await mount(TableNavigation, props);
  try {
    assert.deepEqual(requests[0], { limit: 100, offset: 0 });
    await click(view.element.querySelector('[data-navigation-section=all] [data-table-target="a-0"] + button'));
    assert.match(view.element.querySelector('[data-navigation-section=favorites]').textContent, /Customer A 0/);
    assert.match(view.element.querySelector('[role=tablist]').textContent, /Customer A 0/);
    await click(button(view.element, 'Load more'));
    assert.deepEqual(requests[1], { limit: 100, offset: 100 });
    await change(named(view.element, 'Search loaded tables'), 'Inventory');
    assert.equal(view.element.querySelectorAll('[data-navigation-section=all] [data-table-target]').length, 1);
    await click(view.element.querySelector('[data-navigation-section=all] [data-table-target="a-0"]'));
    assert.deepEqual(selected, ['a-0']);
    await view.update({ ...props, client: second, tableId: 'b-orders' });
    assert.doesNotMatch(view.element.textContent, /Customer A|Inventory/);
    assert.match(view.element.textContent, /Customer B orders/);
    assert.equal(view.element.querySelectorAll('[data-navigation-section=favorites] [data-table-target]').length, 0);
    assert.equal(window.localStorage.length, 0, 'table names and navigation state never enter persistent storage');
  } finally { await view.close(); }
});

test('navigation discards stale catalog responses after switching customer clients', async () => {
  let resolveFirst;
  const first = { listTables: () => new Promise((resolve) => { resolveFirst = resolve; }) };
  const second = { async listTables() { return { items: [{ tableId: 'b', name: 'Second customer only' }], total: 1 }; } };
  const view = await mount(TableNavigation, { client: first, tableId: 'a', locale: 'en' });
  try {
    await view.update({ client: second, tableId: 'b', locale: 'en' });
    await act(async () => resolveFirst({ items: [{ tableId: 'a', name: 'Private first customer' }], total: 1 }));
    assert.doesNotMatch(view.element.textContent, /Private first customer/);
    assert.match(view.element.textContent, /Second customer only/);
  } finally { await view.close(); }
});

test('catalog authorization failures clear previously loaded names and navigation metadata', async () => {
  const items = Array.from({ length: 100 }, (_, index) => ({ tableId: `t-${index}`, name: `Protected name ${index}` }));
  const client = { async listTables({ offset }) { if (offset) throw Object.assign(new Error('Session expired'), { status: 403, code: 'FORBIDDEN' }); return { items, total: 101 }; } };
  const view = await mount(TableNavigation, { client, tableId: 't-0', locale: 'en' });
  try {
    await click(view.element.querySelector('[data-navigation-section=all] [data-table-target="t-0"] + button'));
    await click(button(view.element, 'Load more'));
    assert.match(view.element.querySelector('[role=alert]').textContent, /Session expired/);
    assert.doesNotMatch(view.element.textContent, /Protected name/);
    assert.equal(view.element.querySelector('[role=tablist]'), null);
  } finally { await view.close(); }
});
