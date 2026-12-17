import test from 'node:test';
import assert from 'node:assert/strict';
import { createAgentTools } from '../src/index.js';

const proposal = { changeSetId: 'cs-1', tableId: 't', baseVersion: 1, revision: 1, contentDigest: 'digest', status: 'pending' };
function fixture(limits = {}) {
  const calls = [];
  const client = {
    async getTable(tableId) { calls.push(['describe', tableId]); return { tableId, name: 'Orders', version: 1, rowCount: 2, columns: [{ id: 'column-price', key: 'price', title: 'Price', type: 'number', writable: true }], merges: [{ id: 'merge-price', rowIds: ['r1', 'r2'], columnIds: ['column-price'], columnKeys: ['price'] }], capabilities: { canRead: true } }; },
    async queryTable(tableId, input) { calls.push(['query', tableId, input]); return { rows: [{ id: 'r', cells: { price: 10, secret: 'hidden' } }], snapshotVersion: 1, nextCursor: null }; },
    async aggregateTable(tableId, input) { calls.push(['aggregate', tableId, input]); return { items: [{ total: 10 }], snapshotVersion: 1 }; },
    async createChangeSet(tableId, input, options) { calls.push(['create', tableId, input, options]); return { ...proposal, tableId }; },
    async getChangeSet(id) { calls.push(['get', id]); return proposal; },
    async getChangeSetDiff(id) { calls.push(['diff', id]); return { items: [{ rowId: 'r', columnKey: 'price', before: 10, after: 11 }], total: 1, nextCursor: null }; },
    async cancelChangeSet(id) { calls.push(['cancel', id]); return { ...proposal, status: 'cancelled' }; },
  };
  const tools = createAgentTools({ client, tableIds: ['t'], profile: 'propose', limits });
  const invoke = (name, input) => tools.find(tool => tool.name === name).execute(input);
  return { client, calls, tools, invoke };
}

test('tool set exposes only bounded read/proposal capabilities and projects requested columns', async () => {
  const { tools, invoke, calls } = fixture();
  assert.deepEqual(tools.map(tool => tool.name), ['describe_table', 'query_table_rows', 'aggregate_table_rows', 'create_change_set', 'get_change_set', 'cancel_change_set']);
  const result = await invoke('query_table_rows', { tableId: 't', columns: ['price'], pageSize: 1 });
  assert.deepEqual(result.rows[0].cells, { price: 10 });
  assert.equal(calls[0][2].pageSize, 1);
  await assert.rejects(invoke('query_table_rows', { tableId: 'private', columns: ['price'] }), { code: 'forbidden_table' });
  await assert.rejects(invoke('query_table_rows', { tableId: 't', columns: ['price'], sql: 'SELECT *' }), { code: 'invalid_argument' });
});

test('writes demand stable version/key and reject model-supplied approval escalation', async () => {
  const { invoke, calls } = fixture();
  const input = { tableId: 't', baseVersion: 1, changes: [{ kind: 'setCell', rowId: 'r', columnKey: 'price', value: 11 }], idempotencyKey: 'same-key' };
  const result = await invoke('create_change_set', input);
  assert.equal(result.changeSetId, 'cs-1');
  assert.equal(calls[0][3].idempotencyKey, 'same-key');
  assert.equal(calls[0][2].baseVersion, 1);
  await assert.rejects(invoke('create_change_set', { ...input, autoApprove: true }), { code: 'invalid_argument' });
  await assert.rejects(invoke('create_change_set', { ...input, baseVersion: undefined }), { code: 'invalid_argument' });
  await assert.rejects(invoke('create_change_set', { ...input, idempotencyKey: '' }), { code: 'invalid_argument' });
  await assert.rejects(invoke('create_change_set', { ...input, changes: [{ kind: 'deleteTable' }] }), { code: 'invalid_argument' });
  assert.throws(() => createAgentTools({ client: {}, tableIds: ['t'], profile: 'auto' }), { code: 'invalid_argument' });
});

test('foreign proposal lookup returns no preview and cannot cancel another table', async () => {
  const { client, invoke, calls } = fixture();
  client.getChangeSet = async () => ({ ...proposal, tableId: 'foreign', preview: { secret: 'do not expose' } });
  await assert.rejects(invoke('get_change_set', { changeSetId: 'foreign-cs' }), { code: 'forbidden_table' });
  await assert.rejects(invoke('cancel_change_set', { changeSetId: 'foreign-cs' }), { code: 'forbidden_table' });
  assert.equal(calls.length, 0);
});

test('row, column and byte budgets apply to input and every result', async () => {
  const { client, invoke } = fixture({ maxRows: 1, maxColumns: 1, maxBytes: 1024 });
  await assert.rejects(invoke('query_table_rows', { tableId: 't', columns: ['price'], pageSize: 2 }), { code: 'invalid_argument' });
  await assert.rejects(invoke('query_table_rows', { tableId: 't', columns: ['price', 'secret'] }), { code: 'invalid_argument' });
  client.queryTable = async () => ({ rows: [{ id: 'r', cells: { price: 'x'.repeat(2000) } }], snapshotVersion: 1 });
  await assert.rejects(invoke('query_table_rows', { tableId: 't', columns: ['price'] }), { code: 'result_budget_exceeded' });
  await assert.rejects(invoke('create_change_set', { tableId: 't', baseVersion: 1, changes: [{ kind: 'setCell', rowId: 'r', columnKey: 'price', value: 'x'.repeat(2000) }], idempotencyKey: 'k' }), { code: 'invalid_argument' });
});

test('proposal previews are bounded and preserve immutable approval identity', async () => {
  const { invoke } = fixture();
  const result = await invoke('get_change_set', { changeSetId: 'cs-1' });
  assert.equal(result.contentDigest, 'digest');
  assert.equal(result.revision, 1);
  assert.equal(result.preview.items[0].after, 11);
});

test('Agent grid operations create an immutable proposal and never grant approval or commit', async () => {
  const { invoke, calls, tools } = fixture({ maxRows: 2, maxColumns: 1 });
  const operations = [
    { op: 'format_cells', cells: [{ row_id: 'r1', column_key: 'price' }], format: { fontWeight: 'bold', backgroundColor: '#ffffff' } },
    { op: 'resize_column', target: { by: 'id', value: 'column-price' }, width_px: 180 },
    { op: 'rename_column', target: { by: 'id', value: 'column-price' }, title: 'Quote' },
    { op: 'merge_cells', row_ids: ['r1', 'r2'], column_keys: ['price'] },
  ];
  const result = await invoke('create_change_set', { tableId: 't', baseVersion: 1, operations, userIntent: 'Format quote', idempotencyKey: 'grid-proposal' });
  const create = calls.find((call) => call[0] === 'create');
  assert.deepEqual(create[2], { baseVersion: 1, operations, userIntent: 'Format quote' });
  assert.equal(create[3].idempotencyKey, 'grid-proposal');
  assert.equal(result.status, 'pending');
  assert.equal(result.contentDigest, 'digest');
  assert.deepEqual(Object.keys(result).sort(), ['baseVersion', 'changeSetId', 'contentDigest', 'revision', 'status', 'tableId']);
  assert.equal(tools.length, 6);
  assert.equal(calls.some((call) => ['review', 'commit', 'execute'].includes(call[0])), false);
  const description = await invoke('describe_table', { tableId: 't' });
  assert.equal(description.columns[0].id, 'column-price');
  assert.equal(description.columns[0].writable, true);
  assert.equal(description.merges[0].id, 'merge-price');
});

test('operation schemas reject mixed payloads, index targets and unsupported privileged operations', async () => {
  const { invoke, calls } = fixture();
  const base = { tableId: 't', baseVersion: 1, idempotencyKey: 'rejected' };
  for (const operations of [
    [{ op: 'execute_sql', sql: 'DROP TABLE orders' }],
    [{ op: 'restore_cell_formats', cells: [] }],
    [{ op: 'delete_row', target: { by: 'index', value: 0 } }],
    [{ op: 'resize_column', target: { by: 'id', value: 'column-price' }, width_px: 180, autoApprove: true }],
    [{ op: 'format_cells', cells: [{ row_id: 'r1', column_key: 'price' }], format: { onClick: 'execute' } }],
    [{ op: 'merge_cells', row_ids: ['r1'], column_keys: ['price'], meta: { actor_type: 'system' } }],
  ]) await assert.rejects(invoke('create_change_set', { ...base, operations }), { code: 'invalid_argument' });
  await assert.rejects(invoke('create_change_set', { ...base, operations: [{ op: 'delete_row', target: { by: 'id', value: 'r1' } }], changes: [{ kind: 'setCell', rowId: 'r1', columnKey: 'price', value: 0 }] }), { code: 'invalid_argument' });
  assert.equal(calls.length, 0, 'invalid schemas cannot request table metadata or create proposals');
});

test('format, batch and merge operations share cumulative unique row and column budgets', async () => {
  const { client, invoke, calls } = fixture({ maxRows: 2, maxColumns: 1 });
  const base = { tableId: 't', baseVersion: 1, idempotencyKey: 'bounded' };
  await assert.rejects(invoke('create_change_set', { ...base, operations: [
    { op: 'format_cells', cells: [{ row_id: 'r1', column_key: 'price' }, { row_id: 'r2', column_key: 'price' }], format: { fontWeight: 'bold' } },
    { op: 'merge_cells', row_ids: ['r3'], column_keys: ['price'] },
  ] }), { code: 'invalid_argument' });
  await assert.rejects(invoke('create_change_set', { ...base, operations: [
    { op: 'batch_update', updates: [{ target: { by: 'id', value: 'r1' }, column_key: 'price', value: 1 }, { target: { by: 'id', value: 'r2' }, column_key: 'price', value: 2 }] },
    { op: 'format_cells', cells: [{ row_id: 'r3', column_key: 'price' }], format: { fontWeight: 'bold' } },
  ] }), { code: 'invalid_argument' });
  const original = client.getTable;
  client.getTable = async (id) => ({ ...await original(id), columns: [{ id: 'column-price', key: 'price', title: 'Price', type: 'number' }, { id: 'column-tax', key: 'tax', title: 'Tax', type: 'number' }] });
  await assert.rejects(invoke('create_change_set', { ...base, operations: [
    { op: 'format_cells', cells: [{ row_id: 'r1', column_key: 'price' }], format: { fontWeight: 'bold' } },
    { op: 'format_cells', cells: [{ row_id: 'r1', column_key: 'tax' }], format: { fontWeight: 'bold' } },
  ] }), { code: 'invalid_argument' });
  assert.equal(calls.filter((call) => call[0] === 'create').length, 0);
  const single = fixture({ maxRows: 1, maxColumns: 1 });
  const singleDescribe = single.client.getTable;
  single.client.getTable = async (id) => ({ ...await singleDescribe(id), columns: [{ id: 'column-price', key: 'price', title: 'Price', type: 'number' }, { id: 'column-tax', key: 'tax', title: 'Tax', type: 'number' }] });
  await assert.rejects(single.invoke('create_change_set', { ...base, operations: [{ op: 'unmerge_cells', merge_id: 'merge-price' }] }), { code: 'invalid_argument' });
  await assert.rejects(single.invoke('create_change_set', { ...base, operations: [{ op: 'delete_column', target: { by: 'id', value: 'column-price' } }] }), { code: 'invalid_argument' });
});

test('metadata resolves column and merge IDs while formula or readonly values stay protected', async () => {
  const { client, invoke, calls } = fixture();
  const base = { tableId: 't', baseVersion: 1, idempotencyKey: 'metadata' };
  await invoke('create_change_set', { ...base, operations: [{ op: 'unmerge_cells', merge_id: 'merge-price' }] });
  const original = client.getTable;
  client.getTable = async (id) => ({ ...await original(id), columns: [{ id: 'column-price', key: 'price', title: 'Formula', type: 'formula', writable: false }] });
  await assert.rejects(invoke('create_change_set', { ...base, operations: [{ op: 'update_cell', target: { by: 'id', value: 'r1' }, column_key: 'price', value: 11 }] }), { code: 'invalid_argument' });
  client.getTable = async (id) => ({ ...await original(id), merges: [] });
  await assert.rejects(invoke('create_change_set', { ...base, operations: [{ op: 'unmerge_cells', merge_id: 'missing-geometry' }] }), /region|geometry/i);
  assert.equal(calls.filter((call) => call[0] === 'create').length, 1);
});

test('operation input bytes are bounded before metadata lookup or proposal creation', async () => {
  const { invoke, calls } = fixture({ maxBytes: 1024 });
  await assert.rejects(invoke('create_change_set', { tableId: 't', baseVersion: 1, idempotencyKey: 'large-grid', operations: [
    { op: 'update_cell', target: { by: 'id', value: 'r1' }, column_key: 'price', value: 'x'.repeat(2000) },
  ] }), { code: 'invalid_argument' });
  assert.equal(calls.length, 0);
});

test('all public grid operation families remain proposals and permit sequential stable identities', async () => {
  const { invoke, calls } = fixture();
  const operations = [
    { op: 'add_column', column: { id: 'column-quantity', key: 'quantity', title: 'Quantity', type: 'number', format: { widthPx: 180 } } },
    { op: 'update_cell', target: { by: 'id', value: 'r1' }, column_key: 'price', value: 11 },
    { op: 'batch_update', updates: [{ target: { by: 'id', value: 'r2' }, column_key: 'price', value: 12 }] },
    { op: 'add_row', row_id: 'r3', cells: { price: 13, quantity: 1 }, format: { heightPx: 48, cellFormats: { price: { fontWeight: 'bold' } } } },
    { op: 'resize_row', target: { by: 'id', value: 'r3' }, height_px: 49 },
    { op: 'move_row', target: { by: 'id', value: 'r3' }, before: { by: 'id', value: 'r1' } },
    { op: 'format_cells', cells: [{ row_id: 'r1', column_key: 'price' }], format: { wrapText: true } },
    { op: 'merge_cells', row_ids: ['r1', 'r2'], column_keys: ['price'] },
    { op: 'unmerge_cells', row_ids: ['r1', 'r2'], column_keys: ['price'] },
    { op: 'move_column', target: { by: 'id', value: 'column-quantity' }, before: { by: 'id', value: 'column-price' } },
    { op: 'resize_column', target: { by: 'id', value: 'column-quantity' }, width_px: 200 },
    { op: 'rename_column', target: { by: 'id', value: 'column-quantity' }, title: 'Units' },
    { op: 'delete_row', target: { by: 'id', value: 'r3' } },
    { op: 'delete_column', target: { by: 'id', value: 'column-quantity' } },
  ];
  assert.equal(new Set(operations.map((operation) => operation.op)).size, 14);
  await invoke('create_change_set', { tableId: 't', baseVersion: 1, operations, idempotencyKey: 'all-grid-families' });
  assert.deepEqual(calls.find((call) => call[0] === 'create')[2].operations, operations);
  assert.equal(calls.filter((call) => call[0] === 'describe').length, 1);
});

test('repeated formatting of one cell consumes one unique coordinate budget', async () => {
  const { invoke, calls } = fixture({ maxRows: 1, maxColumns: 1 });
  await invoke('create_change_set', { tableId: 't', baseVersion: 1, idempotencyKey: 'unique-coordinate', operations: [
    { op: 'format_cells', cells: [{ row_id: 'r1', column_key: 'price' }], format: { fontWeight: 'bold' } },
    { op: 'format_cells', cells: [{ row_id: 'r1', column_key: 'price' }], format: { backgroundColor: '#ffffff' } },
  ] });
  assert.equal(calls.filter((call) => call[0] === 'create').length, 1);
});
