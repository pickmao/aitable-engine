import assert from 'node:assert/strict';
import test from 'node:test';
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://customer.local/' });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.HTMLElement = dom.window.HTMLElement;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const { default: React, act } = await import('react');
const { createRoot } = await import('react-dom/client');
const { GridWorkbench } = await import('../GridWorkbench.js');
const h = React.createElement;
const columns = [
  { id: 'col-price', key: 'price', title: 'Price', type: 'number' },
  { id: 'col-qty', key: 'qty', title: 'Quantity', type: 'number' },
  { id: 'col-name', key: 'name', title: 'Name', type: 'text' },
];
function fixture() {
  return { meta: { name: 'Customer orders' }, version: 7, columns, columnOrder: columns.map((column) => column.id),
    rows: [{ id: 'row-a', cells: { price: 12, qty: 2, name: 'Alpha' } },
      { id: 'row-b', cells: { price: 30, qty: 4, name: 'Bravo' } }] };
}
const labels = { edit: 'Edit cell', save: 'Preview change', clear: 'Set to null', cancel: 'Cancel', null: 'null', empty: 'No rows' };
async function mount(table) {
  const calls = [];
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  const props = { table, tableId: 'orders', scopeKey: 'visual-grid', locale: 'en', labels,
    editable: true, busy: false, parseValue: (column, value) => column.type === 'number' ? Number(value) : value,
    displayValue: (value) => String(value ?? ''),
    onOperations: async (ops) => { calls.push(ops); return { ok: true, staged: true }; },
  };
  await act(async () => root.render(h(GridWorkbench, props)));
  return { container, calls,
    async render(nextTable) { await act(async () => root.render(h(GridWorkbench, { ...props, table: nextTable }))); },
    async close() { await act(async () => root.unmount()); container.remove(); } };
}
const cell = (container, row, column) => container.querySelector(`[role=gridcell][data-row-id="${row}"][data-column-key="${column}"]`);
async function click(node, options = {}) { await act(async () => node.dispatchEvent(new window.MouseEvent('click', { bubbles: true, ...options }))); }
async function keydown(node, key, options = {}) { await act(async () => node.dispatchEvent(new window.KeyboardEvent('keydown', { key, bubbles: true, ...options }))); }

test('freezing follows actual header and row geometry after auto table layout', async () => {
  const original = window.HTMLElement.prototype.getBoundingClientRect;
  window.HTMLElement.prototype.getBoundingClientRect = function () {
    let width = 0, height = 0;
    if (this.tagName === 'THEAD') height = 38;
    if (this.classList.contains('row-header-corner')) width = 79;
    if (this.dataset.gridColumnHeader) width = { 'col-price': 160, 'col-qty': 208, 'col-name': 240 }[this.dataset.gridColumnHeader];
    if (this.dataset.gridRowHeader) height = { 'row-a': 44, 'row-b': 61 }[this.dataset.gridRowHeader];
    return { x: 0, y: 0, top: 0, right: width, bottom: height, left: 0, width, height, toJSON() { return {}; } };
  };
  const table = fixture(); table.view = { excel: { freezePane: { frozenRows: 2, frozenColumns: 2 } } };
  table.rows[0].format = { cellFormats: { price: { backgroundColor: '#ff0000' } } };
  const view = await mount(table);
  try {
    const first = cell(view.container, 'row-a', 'price');
    assert.equal(first.style.left, '79px');
    assert.equal(first.style.top, '38px');
    assert.equal(first.style.backgroundColor, 'rgb(255, 0, 0)');
    assert.equal(first.style.getPropertyValue('--aitable-cell-background'), '#ff0000');
    assert.equal(cell(view.container, 'row-a', 'qty').style.left, '239px');
    assert.equal(cell(view.container, 'row-b', 'qty').style.top, '82px');
    assert.equal(view.container.querySelector('[data-grid-column-header="col-qty"]').style.left, '239px');
    assert.equal(view.container.querySelector('[data-grid-row-header="row-b"]').style.top, '82px');
    assert.equal(view.calls.length, 0, 'geometry changes never write data');
  } finally { await view.close(); window.HTMLElement.prototype.getBoundingClientRect = original; }
});

test('resize starts at the rendered size and retains the original 32 pixel minimum', async () => {
  const original = window.HTMLElement.prototype.getBoundingClientRect;
  window.HTMLElement.prototype.getBoundingClientRect = function () {
    const width = this.dataset.gridColumnHeader ? 180 : 0;
    const height = this.dataset.gridRowHeader ? 32 : 0;
    return { width, height, top: 0, right: width, bottom: height, left: 0 };
  };
  const view = await mount(fixture());
  try {
    assert.equal(view.container.querySelector('[data-resize-column-id="col-price"]').getAttribute('aria-valuenow'), '180');
    assert.equal(view.container.querySelector('[data-resize-row-id="row-a"]').getAttribute('aria-valuenow'), '32');
    await keydown(view.container.querySelector('[data-resize-column-id="col-price"]'), 'ArrowRight');
    await keydown(view.container.querySelector('[data-resize-row-id="row-a"]'), 'ArrowUp');
    assert.deepEqual(view.calls, [
      [{ op: 'resize_column', target: { by: 'id', value: 'col-price' }, width_px: 181 }],
      [{ op: 'resize_row', target: { by: 'id', value: 'row-a' }, height_px: 32 }],
    ]);
  } finally { await view.close(); window.HTMLElement.prototype.getBoundingClientRect = original; }
});

test('resizing pins every rendered column track and replays the committed pixel width', async () => {
  const original = window.HTMLElement.prototype.getBoundingClientRect;
  window.HTMLElement.prototype.getBoundingClientRect = function () {
    const width = this.classList.contains('row-header-corner') ? 79
      : { 'col-price': 160, 'col-qty': 208, 'col-name': 240 }[this.dataset.gridColumnHeader] || 0;
    return { width, height: 0, top: 0, right: width, bottom: 0, left: 0 };
  };
  const table = fixture(), view = await mount(table);
  try {
    assert.equal(view.container.querySelector('table').style.tableLayout, '', 'untouched tables retain the original auto layout');
    await keydown(view.container.querySelector('[data-resize-column-id="col-qty"]'), 'ArrowRight');
    assert.deepEqual(view.calls, [[{ op: 'resize_column', target: { by: 'id', value: 'col-qty' }, width_px: 209 }]]);
    assert.equal(view.container.querySelector('table').style.tableLayout, 'fixed');
    assert.equal(view.container.querySelector('table').style.minWidth, '0');
    assert.equal(view.container.querySelector('table').style.width, '687px');
    assert.deepEqual([...view.container.querySelectorAll('colgroup col')].map((node) => node.style.width), ['79px', '160px', '208px', '240px']);
    assert.equal(view.container.querySelector('.row-header-corner').style.maxWidth, '79px');
    assert.equal(cell(view.container, 'row-a', 'qty').style.width, '208px', 'staging must not apply the target resize optimistically');
    const committed = { ...table, version: 8, columns: table.columns.map((column) => column.id === 'col-qty' ? { ...column, format: { widthPx: 209 } } : column) };
    await view.render(committed);
    assert.equal(cell(view.container, 'row-a', 'qty').style.width, '209px');
    assert.equal(view.container.querySelector('table').style.width, '688px');
    assert.deepEqual([...view.container.querySelectorAll('colgroup col')].map((node) => node.style.width), ['79px', '160px', '209px', '240px']);
    assert.equal(table.columns[1].format, undefined, 'pinning cannot mutate the source table');
  } finally { await view.close(); window.HTMLElement.prototype.getBoundingClientRect = original; }

  const restored = fixture(); restored.columns = restored.columns.map((column) => column.id === 'col-qty' ? { ...column, format: { widthPx: 209 } } : column);
  const replay = await mount(restored);
  try {
    assert.equal(replay.container.querySelector('table').style.tableLayout, 'fixed');
    assert.equal(replay.container.querySelector('[data-grid-column-header="col-qty"]').style.width, '209px');
    assert.equal(replay.container.querySelectorAll('colgroup col')[2].style.width, '209px');
    assert.equal(replay.calls.length, 0);
  } finally { await replay.close(); }
});

test('keyboard focus scrolls clear of frozen rows and columns', async () => {
  const original = window.HTMLElement.prototype.getBoundingClientRect;
  window.HTMLElement.prototype.getBoundingClientRect = function () {
    const width = this.classList.contains('row-header-corner') ? 58
      : { 'col-price': 160, 'col-qty': 208, 'col-name': 240 }[this.dataset.gridColumnHeader] || 0;
    if (this.classList.contains('grid-viewport')) return { width: 600, height: 300, left: 20, top: 100, right: 620, bottom: 400 };
    if (this.dataset.rowId === 'row-c' && this.dataset.columnKey === 'qty') return { width: 208, height: 35, left: 220, top: 190, right: 428, bottom: 225 };
    const height = this.tagName === 'THEAD' ? 36 : this.dataset.gridRowHeader ? 35 : 0;
    return { width, height, top: 0, right: width, bottom: height, left: 0 };
  };
  const table = fixture();
  table.rows.push({ id: 'row-c', cells: { price: 1, qty: 1, name: 'Charlie' } }, { id: 'row-d', cells: { price: 2, qty: 2, name: 'Delta' } });
  table.view = { excel: { freezePane: { frozenRows: 2, frozenColumns: 1 } } };
  const view = await mount(table);
  try {
    const area = view.container.querySelector('.grid-viewport');
    Object.defineProperties(area, { clientWidth: { value: 600 }, clientHeight: { value: 300 } });
    area.scrollLeft = 100; area.scrollTop = 200;
    const previous = cell(view.container, 'row-d', 'qty');
    await act(async () => previous.focus());
    await keydown(previous, 'ArrowUp');
    assert.equal(document.activeElement, cell(view.container, 'row-c', 'qty'));
    assert.equal(area.scrollLeft, 82, 'the focused cell must clear the 58 px row header and 160 px frozen column');
    assert.equal(area.scrollTop, 184, 'the focused cell must clear the 36 px header and two 35 px frozen rows');
    assert.equal(view.calls.length, 0, 'focus compensation is a local view change');
  } finally { await view.close(); window.HTMLElement.prototype.getBoundingClientRect = original; }
});

test('a rectangular selection draws its outside edges and preserves cell formats', async () => {
  const table = fixture(); table.rows[0].format = { cellFormats: { price: { backgroundColor: '#ffeeaa' } } };
  const view = await mount(table);
  try {
    await click(cell(view.container, 'row-a', 'price'));
    await click(cell(view.container, 'row-b', 'qty'), { shiftKey: true });
    const topLeft = cell(view.container, 'row-a', 'price');
    const bottomRight = cell(view.container, 'row-b', 'qty');
    assert.equal(view.container.querySelectorAll('.aitable-selection-outline').length, 4);
    assert.ok(topLeft.classList.contains('aitable-selection-top'));
    assert.ok(topLeft.classList.contains('aitable-selection-left'));
    assert.equal(topLeft.classList.contains('aitable-selection-bottom'), false);
    assert.equal(topLeft.classList.contains('aitable-selection-right'), false);
    assert.ok(bottomRight.classList.contains('aitable-selection-bottom'));
    assert.ok(bottomRight.classList.contains('aitable-selection-right'));
    assert.equal(bottomRight.classList.contains('aitable-selection-top'), false);
    assert.equal(topLeft.style.backgroundColor, 'rgb(255, 238, 170)');
    assert.ok(topLeft.classList.contains('cell-number'));
    assert.equal(cell(view.container, 'row-a', 'name').classList.contains('cell-number'), false);
    assert.ok(bottomRight.querySelector('.grid-fill-handle'));
    assert.equal(view.container.querySelector('tbody tr').style.height, '', 'the visual default remains CSS-driven');
    assert.equal(view.container.querySelectorAll('.grid-header-menu-button svg.workbench-icon').length, 5);
  } finally { await view.close(); }
});

test('selecting a covered merge coordinate highlights its rendered anchor', async () => {
  const table = fixture();
  table.merges = [{ id: 'merge', rowIds: ['row-a'], columnIds: ['col-price', 'col-qty'] }];
  const view = await mount(table);
  try {
    const address = view.container.querySelector('[aria-label="Go to cell or range"]');
    await act(async () => {
      Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(address, 'B1');
      address.dispatchEvent(new window.Event('input', { bubbles: true }));
    });
    await keydown(address, 'Enter');
    const anchor = cell(view.container, 'row-a', 'price');
    assert.equal(cell(view.container, 'row-a', 'qty'), null);
    assert.equal(anchor.getAttribute('aria-selected'), 'true');
    for (const edge of ['top', 'bottom', 'left', 'right']) assert.ok(anchor.classList.contains(`aitable-selection-${edge}`));
    assert.ok(anchor.querySelector('.aitable-selection-outline'));
    assert.equal(view.calls.length, 0);
  } finally { await view.close(); }
});
