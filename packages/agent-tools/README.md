# @aitable/agent-tools

Framework-neutral tools for your own server-side Agent. Your runtime can map `{name,description,inputSchema,execute}` into its model SDK's tool format. No model SDK is installed and no tool sends data to a model or vendor.

```js
import { createClient } from '@aitable/client';
import { createAgentTools } from '@aitable/agent-tools';

// Create both per delegated request; never share one user's token globally.
const client = createClient({
  baseUrl: 'http://engine.internal:8000/integrations/v1',
  getHeaders: () => ({ Authorization: `Bearer ${customerDelegation}` }),
});
const tools = createAgentTools({
  client, tableIds: ['orders'], profile: 'propose',
  limits: { maxRows: 100, maxColumns: 20, maxBytes: 65536 },
});
const describe = tools.find(tool => tool.name === 'describe_table');
const table = await describe.execute({ tableId: 'orders' });
const query = tools.find(tool => tool.name === 'query_table_rows');
const page = await query.execute({
  tableId: 'orders', columns: ['price'], pageSize: 10,
  snapshotVersion: table.version,
});
```

Available tools: `describe_table`, `query_table_rows`, `aggregate_table_rows`, `create_change_set`, `get_change_set`, `cancel_change_set`. Tool names use snake case. Top-level arguments use camel case; native grid operation fields use the engine's snake case names.

`create_change_set` requires `tableId`, `baseVersion`, `idempotencyKey`, optional `userIntent`, and exactly one payload:

- `changes: [{kind:'setCell',rowId,columnKey,value}]` preserves the existing single-cell proposal contract.
- `operations: GridOperation[]` supports cell and batch updates, formatting, merge/unmerge, row/column insertion, deletion, movement, resizing, and column renaming.

```js
const propose = tools.find(tool => tool.name === 'create_change_set');
const proposal = await propose.execute({
  tableId: 'orders', baseVersion: table.version,
  idempotencyKey: 'customer-request-123',
  userIntent: 'Highlight the selected quote',
  operations: [{
    op: 'format_cells',
    cells: [{ row_id: page.rows[0].id, column_key: 'price' }],
    format: { fontWeight: 'bold', backgroundColor: '#fff2cc' },
  }],
});
```

Both payloads return immutable proposal metadata for trusted human review. No tool can approve or commit. Your host may use the ordinary client under the human user's separately authorized session to review and commit. Targets must use stable IDs (`{by:'id',value:'...'}`); column operations use the column IDs returned by `describe_table`. New columns require an explicit unique ID and key; new row IDs may be omitted for deterministic server allocation. Internal restore operations, SQL, transaction metadata, and model-supplied approval fields are rejected.

Each execution independently validates the input schema, table allowlist, JSON values and byte budget. Unknown fields such as SQL, autoApprove and delegated identity are rejected. Queries require explicit columns and bounded pages. Proposal lookups verify table scope before exposing diffs or cancelling. `get_change_set` returns at most one bounded preview page; its cursor indicates any remaining preview. Oversized outputs fail with `result_budget_exceeded` rather than returning unbounded cell content. These client-side limits supplement the engine's independently enforced authentication, ACLs and budgets.

Grid proposals read table metadata once to resolve column IDs, check value writes against formula/readonly columns, and count cumulative unique affected rows, columns, and cells across every operation. `maxRows` and `maxColumns` apply to the complete proposal, including formatting and merge regions; the cell budget is at most `maxRows × maxColumns`, capped at 10,000. Row and column structure changes count the cells they affect, so a column deletion can exceed the row budget even when its input contains one operation. Unmerge by ID requires merge geometry in table metadata; without it, specify the explicit `row_ids`/`column_keys` region. `describe_table` returns bounded merge geometry and column metadata, with truncation flags. The tools never fetch a full data snapshot to calculate these limits.

Model credentials and database passwords remain in your backend. If your Agent uses an external model, your runtime is responsible for deciding which tool results can leave your environment. The tools themselves do not select or call a model.

Licensed under [AGPL-3.0-only](./LICENSE). See [NOTICE](./NOTICE). Build the local tarballs with `npm run pack:developer` from the [workspace root](../../examples/react-self-hosted/README.md).
