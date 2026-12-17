import { createClient, type CreateChangeSetInput, type GridOperation, type TableSpec } from '../../src/index.js';

const client = createClient({ baseUrl: '/api/aitable' });
const table: TableSpec = {
  meta: { version: 'tablespec.v2', name: '订单' },
  columns: [{ id: 'c1', key: 'total', title: '金额', type: 'number', writable: true, format: { widthPx: 180 } }],
  rows: [{ id: 'r1', cells: { total: 100 }, format: { heightPx: 48, cellFormats: { total: { fontWeight: 'bold', backgroundColor: '#ffffff' } } } }],
  columnOrder: ['c1'],
  merges: [{ id: 'merge1', rowIds: ['r1'], columnIds: ['c1'], columnKeys: ['total'] }],
  view: { frozenRows: 1 },
};
const operations: GridOperation[] = [
  { op: 'update_cell', target: { by: 'id', value: 'r1' }, column_key: 'total', value: 125 },
  { op: 'batch_update', updates: [{ target: { by: 'id', value: 'r1' }, column_key: 'total', value: 200 }] },
  { op: 'format_cells', cells: [{ row_id: 'r1', column_key: 'total' }], format: { fontWeight: 'bold', textColor: null } },
  { op: 'resize_row', target: { by: 'id', value: 'r1' }, height_px: 48 },
  { op: 'resize_column', target: { by: 'id', value: 'c1' }, width_px: null },
  { op: 'add_row', cells: { total: 200 }, before: { by: 'id', value: 'r1' } },
  { op: 'add_column', column: { id: 'c-status', key: 'status', title: '状态', type: 'text' } },
  { op: 'delete_row', target: { by: 'id', value: 'r1' } },
  { op: 'delete_column', target: { by: 'id', value: 'c1' } },
  { op: 'move_row', target: { by: 'id', value: 'r1' }, after: { by: 'id', value: 'r2' } },
  { op: 'move_column', target: { by: 'id', value: 'c1' }, before: { by: 'id', value: 'c2' } },
  { op: 'rename_column', target: { by: 'id', value: 'c1' }, title: '报价' },
  { op: 'merge_cells', row_ids: ['r1'], column_keys: ['total', 'status'] },
  { op: 'unmerge_cells', merge_id: 'merge1' },
  { op: 'unmerge_cells', row_ids: ['r1'], column_keys: ['total', 'status'] },
];
const existingInput: CreateChangeSetInput = { baseVersion: 1, changes: [{ kind: 'setCell', rowId: 'r1', columnKey: 'total', value: 125 }] };
const gridInput: CreateChangeSetInput = { baseVersion: 1, operations, userIntent: '修改表格' };
void client.createTable({ table });
void client.createChangeSet('orders', existingInput, { idempotencyKey: 'existing' });
void client.createChangeSet('orders', gridInput, { idempotencyKey: 'grid' });
void client.getTableSnapshot('orders').then(snapshot => snapshot.table.rows[0].format?.cellFormats?.total.fontWeight);
void client.getTable('orders').then(description => [description.workspaceId, description.schemaHash, description.columns[0].writable]);
void client.createRedoProposal('orders', { baseVersion: 1, targetTransactionId: 'undo-1' }, { idempotencyKey: 'redo' });
void client.previewExcel({ contentBase64: 'UEs=', filename: '订单.xlsx', sheetName: '订单' }).then(preview => preview.sheets[0].name);
void client.exportTableXlsx('orders', { snapshotVersion: 1 }).then(result => [result.filename, result.contentBase64, result.contentType]);

// @ts-expect-error A proposal must choose changes or operations, never both.
const mixed: CreateChangeSetInput = { baseVersion: 1, changes: [], operations: [] };
// @ts-expect-error A proposal needs an explicit supported operation payload.
const empty: CreateChangeSetInput = { baseVersion: 1 };
// @ts-expect-error SQL is never a public grid operation.
const sql: GridOperation = { op: 'execute_sql', sql: 'UPDATE orders SET total=0' };
// @ts-expect-error Internal rollback operations are generated only by the engine.
const restore: GridOperation = { op: 'restore_cell_formats', cells: [] };
// @ts-expect-error Public operations require stable ID targets.
const indexed: GridOperation = { op: 'delete_row', target: { by: 'index', value: 0 } };
// @ts-expect-error New columns need a stable ID, in addition to their business key.
const columnWithoutId: GridOperation = { op: 'add_column', column: { key: 'new', title: 'New', type: 'text' } };
// @ts-expect-error Write proposal retries require an explicit idempotency key.
void client.createRedoProposal('orders', {});
void [mixed, empty, sql, restore, indexed, columnWithoutId];
