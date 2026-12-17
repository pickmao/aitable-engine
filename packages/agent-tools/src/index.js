import { AITableError } from '@aitable/client';

const encoder = new TextEncoder();
const object = (properties, required = []) => ({ type: 'object', properties, required, additionalProperties: false });
const text = (maxLength = 256) => ({ type: 'string', minLength: 1, maxLength, pattern: '\\S' });
const integer = (maximum) => ({ type: 'integer', minimum: 0, ...(maximum === undefined ? {} : { maximum }) });
const array = (items, maximum, minimum = 0) => ({ type: 'array', items, minItems: minimum, maxItems: maximum });
const invalid = (message) => new AITableError({ code: 'invalid_argument', message, retryable: false });

function validate(value, schema, path = 'arguments') {
  if (schema.oneOf) {
    const matches = schema.oneOf.filter(candidate => { try { validate(value, candidate, path); return true; } catch { return false; } });
    if (matches.length !== 1) throw invalid(`${path} must match exactly one allowed payload`);
  }
  if (schema.anyOf) {
    if (!schema.anyOf.some(candidate => { try { validate(value, candidate, path); return true; } catch { return false; } })) throw invalid(`${path} does not match an allowed value`);
    return;
  }
  if (schema.type === 'object') {
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw invalid(`${path} must be an object`);
    for (const key of schema.required ?? []) if (!Object.hasOwn(value, key)) throw invalid(`${path}.${key} is required`);
    for (const key of Object.keys(value)) {
      const childSchema = Object.hasOwn(schema.properties, key) ? schema.properties[key] : schema.additionalProperties;
      if (!childSchema || childSchema === false) throw invalid(`${path}.${key} is not allowed`);
      if (childSchema !== true) validate(value[key], childSchema, `${path}.${key}`);
    }
  } else if (schema.type === 'array') {
    if (!Array.isArray(value) || value.length < (schema.minItems ?? 0) || value.length > schema.maxItems) throw invalid(`${path} has an invalid number of items`);
    value.forEach((entry, index) => validate(entry, schema.items, `${path}[${index}]`));
  } else if (schema.type === 'string') {
    if (typeof value !== 'string' || value.length < (schema.minLength ?? 0) || value.length > (schema.maxLength ?? Infinity) || (schema.pattern && !new RegExp(schema.pattern).test(value))) throw invalid(`${path} must be a non-empty bounded string`);
  } else if (schema.type === 'integer') {
    if (!Number.isSafeInteger(value) || value < (schema.minimum ?? -Infinity) || value > (schema.maximum ?? Infinity)) throw invalid(`${path} must be an integer in the allowed range`);
  } else if (schema.type === 'number') {
    if (typeof value !== 'number' || !Number.isFinite(value) || value < (schema.minimum ?? -Infinity) || value > (schema.maximum ?? Infinity)) throw invalid(`${path} must be a finite number in the allowed range`);
  } else if (schema.type === 'boolean') {
    if (typeof value !== 'boolean') throw invalid(`${path} must be boolean`);
  } else if (schema.type === 'null' && value !== null) {
    throw invalid(`${path} must be null`);
  }
  if (schema.enum && !schema.enum.includes(value)) throw invalid(`${path} is outside the permitted values`);
  if (schema.const !== undefined && value !== schema.const) throw invalid(`${path} must equal ${schema.const}`);
}

function assertJson(value, path = 'arguments', ancestors = new Set(), depth = 0) {
  if (depth > 30) throw invalid(`${path} is nested too deeply`);
  if (value === null || typeof value === 'string' || typeof value === 'boolean' || (typeof value === 'number' && Number.isFinite(value))) return;
  if (typeof value !== 'object' || !value || ancestors.has(value)) throw invalid(`${path} must contain only finite JSON values`);
  if (!Array.isArray(value) && Object.getPrototypeOf(value) !== Object.prototype && Object.getPrototypeOf(value) !== null) throw invalid(`${path} must be plain JSON data`);
  ancestors.add(value);
  for (const [key, child] of Object.entries(value)) assertJson(child, `${path}.${key}`, ancestors, depth + 1);
  ancestors.delete(value);
}

function budget(value, maximum, input = false) {
  try {
    if (input) assertJson(value);
    const serialized = JSON.stringify(value);
    if (serialized === undefined || encoder.encode(serialized).byteLength > maximum) throw new Error('budget');
  } catch (error) {
    if (error instanceof AITableError) throw error;
    throw new AITableError({ code: input ? 'invalid_argument' : 'result_budget_exceeded', message: `${input ? 'Tool arguments' : 'Tool result'} exceeded the configured JSON byte budget`, retryable: false });
  }
  return value;
}

function freezeDeep(value) {
  for (const child of Object.values(value)) if (child && typeof child === 'object') freezeDeep(child);
  return Object.freeze(value);
}

function metadata(proposal) {
  const { changeSetId, tableId, baseVersion, revision, contentDigest, status } = proposal;
  return { changeSetId, tableId, baseVersion, revision, contentDigest, status };
}

/** Each instance is restricted to a request's table scope and exposes no approval/commit tool. */
export function createAgentTools({ client, tableIds, profile = 'propose', limits = {} } = {}) {
  if (!client || profile !== 'propose' || !Array.isArray(tableIds) || !tableIds.length || tableIds.some(id => typeof id !== 'string' || !id.trim())) throw invalid('Provide a client, non-empty tableIds and the propose profile');
  const maxRows = limits.maxRows ?? 100;
  const maxColumns = limits.maxColumns ?? 20;
  const maxBytes = limits.maxBytes ?? 65536;
  for (const [name, value] of Object.entries({ maxRows, maxColumns, maxBytes })) if (!Number.isSafeInteger(value) || value < 1) throw invalid(`${name} must be a positive safe integer`);
  if (!Number.isSafeInteger(maxRows * maxColumns)) throw invalid('The configured change budget is too large');
  const allowed = new Set(tableIds);
  function allow(tableId) {
    if (!allowed.has(tableId)) throw new AITableError({ code: 'forbidden_table', message: 'This table is outside the Agent tool scope', retryable: false });
  }
  const tableIdSchema = { ...text(200), enum: [...allowed] };
  const keySchema = text(200);
  const columnArray = array(keySchema, maxColumns, 1);
  const filterItem = object({ columnKey: keySchema, op: { enum: ['eq', 'ne', 'gt', 'gte', 'lt', 'lte', 'contains', 'in', 'isNull'] }, value: {} }, ['columnKey', 'op']);
  const filter = { anyOf: [filterItem, array(filterItem, maxColumns, 1)] };
  const versionSchema = { ...integer(), minimum: 1 };
  const querySchema = object({ tableId: tableIdSchema, columns: columnArray, filter, orderBy: array(object({ columnKey: keySchema, direction: { enum: ['asc', 'desc'] } }, ['columnKey']), maxColumns), pageSize: { ...integer(maxRows), minimum: 1 }, cursor: text(4096), snapshotVersion: versionSchema }, ['tableId', 'columns']);
  const aggregateSchema = object({ tableId: tableIdSchema, aggregates: array(object({ op: { enum: ['count', 'sum', 'avg', 'min', 'max'] }, columnKey: keySchema, as: keySchema }, ['op']), maxColumns, 1), groupBy: array(keySchema, maxColumns), filter, snapshotVersion: versionSchema }, ['tableId', 'aggregates']);
  const maxCells = Math.min(maxRows * maxColumns, 10000);
  const nullable = (schema) => ({ anyOf: [schema, { type: 'null' }] });
  const record = (schema) => ({ type: 'object', properties: {}, additionalProperties: schema });
  const target = object({ by: { const: 'id' }, value: keySchema }, ['by', 'value']);
  const cell = object({ row_id: keySchema, column_key: keySchema }, ['row_id', 'column_key']);
  const update = object({ target, column_key: keySchema, value: {} }, ['target', 'column_key', 'value']);
  const color = { type: 'string', pattern: '^#[0-9a-fA-F]{6}$' };
  const border = object({ style: { const: 'solid' }, widthPx: { const: 1 }, color }, ['style', 'widthPx', 'color']);
  const formatProperties = {
    fontFamily: nullable({ enum: ['Arial', 'Calibri', 'Times New Roman', 'Courier New', 'Verdana', 'Georgia', 'Microsoft YaHei', 'SimSun', 'SimHei', 'sans-serif', 'serif', 'monospace'] }),
    fontSizePx: nullable({ type: 'number', minimum: 8, maximum: 48 }),
    fontWeight: nullable({ enum: ['bold', 'normal'] }), fontStyle: nullable({ enum: ['italic', 'normal'] }),
    textColor: nullable(color), backgroundColor: nullable(color),
    horizontalAlign: nullable({ enum: ['left', 'center', 'right'] }), verticalAlign: nullable({ enum: ['top', 'middle', 'bottom'] }),
    numberFormat: nullable({ enum: ['general', '0', '0.00', '#,##0.00', '0.00%', 'yyyy-mm-dd'] }),
    wrapText: nullable({ type: 'boolean' }), textDecoration: nullable(array({ enum: ['underline', 'line-through'] }, 2)),
    border: nullable(object({ top: border, right: border, bottom: border, left: border })),
  };
  const format = nullable(object(formatProperties));
  const rowFormat = nullable(object({ heightPx: { ...integer(320), minimum: 32 }, cellFormats: record(format) }));
  const column = object({ id: keySchema, key: keySchema, title: text(255), type: { enum: ['text', 'number', 'boolean', 'date', 'formula', 'select'] },
    format: nullable(object({ ...formatProperties, widthPx: { ...integer(640), minimum: 80 } })), required: { type: 'boolean' }, expr: { type: 'string', maxLength: 4000 }, result_type: { enum: ['text', 'number', 'boolean', 'date'] } }, ['id', 'key', 'type']);
  const operation = (op, properties, required = []) => object({ op: { const: op }, ...properties }, ['op', ...required]);
  const region = { row_ids: array(keySchema, maxRows, 1), column_keys: array(keySchema, maxColumns, 1) };
  const operationSchema = { anyOf: [
    operation('update_cell', { target, column_key: keySchema, value: {} }, ['target', 'column_key', 'value']),
    operation('batch_update', { updates: array(update, maxCells, 1) }, ['updates']),
    operation('add_row', { row_id: keySchema, cells: record({}), format: rowFormat, before: target, after: target }, ['cells']),
    operation('delete_row', { target }, ['target']),
    operation('move_row', { target, before: target, after: target }, ['target']),
    operation('resize_row', { target, height_px: nullable({ ...integer(320), minimum: 32 }) }, ['target', 'height_px']),
    operation('add_column', { column, before: target, after: target }, ['column']),
    operation('delete_column', { target }, ['target']),
    operation('move_column', { target, before: target, after: target }, ['target']),
    operation('resize_column', { target, width_px: nullable({ ...integer(640), minimum: 80 }) }, ['target', 'width_px']),
    operation('rename_column', { target, title: text(255) }, ['target', 'title']),
    operation('format_cells', { cells: array(cell, maxCells, 1), format }, ['cells', 'format']),
    operation('merge_cells', { ...region, merge_id: keySchema }, ['row_ids', 'column_keys']),
    operation('unmerge_cells', region, ['row_ids', 'column_keys']),
    operation('unmerge_cells', { merge_id: keySchema }, ['merge_id']),
  ] };
  const createBase = { tableId: tableIdSchema, baseVersion: versionSchema, userIntent: text(4000), idempotencyKey: text() };
  const changesSchema = array(object({ kind: { const: 'setCell' }, rowId: keySchema, columnKey: keySchema, value: {} }, ['kind', 'rowId', 'columnKey', 'value']), Math.min(maxRows * maxColumns, 1000), 1);
  const operationsSchema = array(operationSchema, 1000, 1);
  const createSchema = { ...object({ ...createBase, changes: changesSchema, operations: operationsSchema }, ['tableId', 'baseVersion', 'idempotencyKey']), oneOf: [
    object({ ...createBase, changes: changesSchema }, ['tableId', 'baseVersion', 'changes', 'idempotencyKey']),
    object({ ...createBase, operations: operationsSchema }, ['tableId', 'baseVersion', 'operations', 'idempotencyKey']),
  ] };
  const proposalSchema = object({ changeSetId: text() }, ['changeSetId']);

  function checkCounts(items, rowsName, columnKeys) {
    if (!Array.isArray(items) || items.length > maxRows || (columnKeys && columnKeys.size > maxColumns)) throw new AITableError({ code: 'result_budget_exceeded', message: `${rowsName} exceeded the configured row or column budget`, retryable: false });
  }

  function checkOperationBudget(operations, table) {
    if (!Array.isArray(table.columns)) throw invalid('The service returned no column metadata');
    const columnsById = new Map(table.columns.map((column) => [column.id || column.key, column]));
    const originalRowCount = table.rowCount;
    const touchedRows = new Set(), touchedColumns = new Set(), addedRows = new Set(), wholeColumns = new Set();
    const cellsByColumn = new Map();
    function columnByKey(key, values = false) {
      const column = [...columnsById.values()].find((item) => item.key === key);
      if (!column) throw invalid('Operation references an unknown column key');
      if (values && (column.writable === false || column.expr || column.type === 'formula')) throw invalid('Readonly and formula columns cannot receive cell values');
      return column;
    }
    function columnById(id) {
      const column = columnsById.get(id);
      if (!column) throw invalid('Operation references an unknown column ID');
      return column;
    }
    function touchCell(rowId, columnKey, values = false) {
      columnByKey(columnKey, values);
      touchedRows.add(rowId); touchedColumns.add(columnKey);
      if (!cellsByColumn.has(columnKey)) cellsByColumn.set(columnKey, new Set());
      cellsByColumn.get(columnKey).add(rowId);
    }
    function touchWholeRow(rowId) {
      touchedRows.add(rowId);
      for (const column of columnsById.values()) touchCell(rowId, column.key);
    }
    function touchWholeColumn(key) {
      if (!Number.isSafeInteger(originalRowCount) || originalRowCount < 0) throw invalid('Structural column operations require valid rowCount metadata');
      touchedColumns.add(key); wholeColumns.add(key);
    }
    function enforce() {
      const wholeRowCount = wholeColumns.size ? originalRowCount + addedRows.size : 0;
      const rowCount = Math.max(wholeRowCount, touchedRows.size);
      let cellCount = wholeRowCount * wholeColumns.size;
      for (const [key, rows] of cellsByColumn) if (!wholeColumns.has(key)) cellCount += rows.size;
      if (rowCount > maxRows || touchedColumns.size > maxColumns || cellCount > maxCells) throw invalid('The proposal exceeds the unique affected row, column or cell budget');
    }
    for (const [index, op] of operations.entries()) {
      if (op.before && op.after) throw invalid('Use only one insertion anchor: before or after');
      if (op.target && (op.before?.value === op.target.value || op.after?.value === op.target.value)) throw invalid('An item cannot be its own insertion anchor');
      if (op.op.includes('column')) {
        for (const anchor of [op.before, op.after].filter(Boolean)) columnById(anchor.value);
      }
      if (op.op === 'update_cell') touchCell(op.target.value, op.column_key, true);
      else if (op.op === 'batch_update') for (const update of op.updates) touchCell(update.target.value, update.column_key, true);
      else if (op.op === 'format_cells') for (const cell of op.cells) touchCell(cell.row_id, cell.column_key);
      else if (op.op === 'add_row') {
        const id = op.row_id || `new-row:${index}`;
        if (addedRows.has(id)) throw invalid('New row IDs must be unique within the proposal');
        addedRows.add(id);
        for (const key of Object.keys(op.cells)) { validate(key, keySchema, 'column key'); columnByKey(key, true); }
        for (const key of Object.keys(op.format?.cellFormats || {})) columnByKey(key);
        touchWholeRow(id);
      } else if (['delete_row', 'move_row'].includes(op.op)) touchWholeRow(op.target.value);
      else if (op.op === 'resize_row') touchedRows.add(op.target.value);
      else if (op.op === 'add_column') {
        const { column } = op;
        if (columnsById.has(column.id) || [...columnsById.values()].some((item) => item.key === column.key)) throw invalid('New column IDs and keys must be unique');
        columnsById.set(column.id, column);
        touchWholeColumn(column.key);
      } else if (['delete_column', 'move_column'].includes(op.op)) {
        const column = columnById(op.target.value);
        touchWholeColumn(column.key);
        if (op.op === 'delete_column') {
          if (columnsById.size < 2) throw invalid('A table must retain at least one column');
          columnsById.delete(op.target.value);
        }
      } else if (['resize_column', 'rename_column'].includes(op.op)) touchedColumns.add(columnById(op.target.value).key);
      else if (['merge_cells', 'unmerge_cells'].includes(op.op)) {
        let rows = op.row_ids, keys = op.column_keys;
        if (op.op === 'unmerge_cells' && op.merge_id) {
          const merge = table.merges?.find((item) => item.id === op.merge_id);
          rows = merge?.rowIds;
          keys = merge?.columnKeys || merge?.columnIds?.map((id) => columnById(id).key);
          if (!Array.isArray(rows) || !rows.length || !Array.isArray(keys) || !keys.length) throw invalid('Unmerge requires merge geometry metadata; use an explicit row_ids/column_keys region');
        }
        if (new Set(rows).size > maxRows || new Set(keys).size > maxColumns || rows.length * keys.length > maxCells) throw invalid('The merge region exceeds the row, column or cell budget');
        for (const row of rows) for (const key of keys) touchCell(row, key);
      }
      enforce();
    }
  }

  function tool(name, description, inputSchema, execute) {
    return Object.freeze({
      name, description, inputSchema: freezeDeep(inputSchema),
      async execute(input, options = {}) {
        // Resource checking precedes schema enums so out-of-scope errors never echo a resource.
        if (input?.tableId !== undefined) allow(input.tableId);
        budget(input, maxBytes, true);
        validate(input, inputSchema);
        return budget(await execute(input, { signal: options.signal }), maxBytes);
      },
    });
  }

  return Object.freeze([
    tool('describe_table', 'Describe an authorized table, its current version, and a bounded column list. No cell data is returned.', object({ tableId: tableIdSchema }, ['tableId']), async ({ tableId }, options) => {
      const table = await client.getTable(tableId, options);
      allow(table.tableId);
      const columns = table.columns.slice(0, maxColumns).map(({ id, key, title, type, writable }) => ({ ...(id ? { id } : {}), key, title, type, ...(typeof writable === 'boolean' ? { writable } : {}) }));
      const visibleKeys = new Set(columns.map((column) => column.key));
      const merges = (table.merges || []).filter((merge) => Array.isArray(merge.rowIds) && merge.rowIds.length <= maxRows && Array.isArray(merge.columnKeys) && merge.columnKeys.length <= maxColumns && merge.columnKeys.every((key) => visibleKeys.has(key)))
        .slice(0, maxRows).map(({ id, rowIds, columnIds, columnKeys }) => ({ id, rowIds, columnIds, columnKeys }));
      return { tableId: table.tableId, name: table.name, version: table.version, rowCount: table.rowCount, columns, totalColumns: table.columns.length, columnsTruncated: table.columns.length > columns.length, merges, mergesTruncated: (table.merges?.length || 0) > merges.length, capabilities: table.capabilities };
    }),
    tool('query_table_rows', 'Read a projected, bounded page of authorized rows. Preserve snapshotVersion and cursor across pages; never retrieve an entire table by default.', querySchema, async ({ tableId, ...input }, options) => {
      if (new Set(input.columns).size !== input.columns.length) throw invalid('columns must be unique');
      const result = await client.queryTable(tableId, { ...input, pageSize: input.pageSize ?? maxRows }, options);
      checkCounts(result.rows, 'Query result');
      if (result.rows.length > (input.pageSize ?? maxRows)) throw new AITableError({ code: 'result_budget_exceeded', message: 'Query returned more rows than requested', retryable: false });
      const rows = result.rows.map(row => ({ id: row.id, cells: Object.fromEntries(input.columns.filter(key => Object.hasOwn(row.cells, key)).map(key => [key, row.cells[key]])) }));
      return { rows, snapshotVersion: result.snapshotVersion, nextCursor: result.nextCursor ?? null };
    }),
    tool('aggregate_table_rows', 'Calculate bounded server-side counts, sums, averages or groups over authorized rows; no raw SQL is accepted.', aggregateSchema, async ({ tableId, ...input }, options) => {
      for (const aggregate of input.aggregates) if (aggregate.op !== 'count' && !aggregate.columnKey) throw invalid('A non-count aggregate requires columnKey');
      const keys = new Set([...(input.groupBy ?? []), ...input.aggregates.map(item => item.columnKey).filter(Boolean)]);
      if (keys.size > maxColumns) throw invalid('The aggregate exceeds the column budget');
      const result = await client.aggregateTable(tableId, input, options);
      checkCounts(result.items, 'Aggregate result', new Set(result.items.flatMap(item => Object.keys(item))));
      return { items: result.items, snapshotVersion: result.snapshotVersion };
    }),
    tool('create_change_set', 'Create a bounded setCell or grid-operation proposal using the version actually read and a stable idempotencyKey. Formatting, merges and row/column operations still require trusted human confirmation. This tool cannot approve or commit it.', createSchema, async ({ tableId, idempotencyKey, ...input }, options) => {
      if (input.operations) {
        const table = await client.getTable(tableId, options);
        allow(table.tableId);
        if (table.tableId !== tableId) throw invalid('The service returned different table metadata');
        checkOperationBudget(input.operations, table);
      } else {
        const rows = new Set(input.changes.map(change => change.rowId));
        const columns = new Set(input.changes.map(change => change.columnKey));
        if (rows.size > maxRows || columns.size > maxColumns) throw invalid('The proposal exceeds the row or column budget');
        const coordinates = new Set();
        for (const change of input.changes) {
          const coordinate = JSON.stringify([change.rowId, change.columnKey]);
          if (coordinates.has(coordinate)) throw invalid('A proposal cannot contain duplicate cell targets');
          coordinates.add(coordinate);
        }
      }
      const result = await client.createChangeSet(tableId, input, { ...options, idempotencyKey });
      allow(result.tableId);
      return metadata(result);
    }),
    tool('get_change_set', 'Read an authorized proposal and a bounded trusted preview; revision and contentDigest identify its immutable content.', proposalSchema, async ({ changeSetId }, options) => {
      const proposal = await client.getChangeSet(changeSetId, options);
      allow(proposal.tableId);
      const diff = await client.getChangeSetDiff(changeSetId, { pageSize: maxRows }, options);
      checkCounts(diff.items, 'Proposal preview', new Set(diff.items.map(item => item.columnKey)));
      return { ...metadata(proposal), preview: { items: diff.items.map(({ rowId, columnKey, before, after }) => ({ rowId, columnKey, before, after })), total: diff.total, nextCursor: diff.nextCursor ?? null } };
    }),
    tool('cancel_change_set', 'Request cancellation of an authorized proposal. The service determines which states remain cancellable.', proposalSchema, async ({ changeSetId }, options) => {
      const proposal = await client.getChangeSet(changeSetId, options);
      allow(proposal.tableId);
      const result = await client.cancelChangeSet(changeSetId, options);
      allow(result.tableId);
      return metadata(result);
    }),
  ]);
}
