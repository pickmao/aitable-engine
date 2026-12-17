import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { AITableError, createClient, createHttpAgentTransport } from '../src/index.js';

const ok = (data) => Response.json({ ok: true, data, requestId: 'request-1' });

test('clients isolate credentials, encode IDs, and preserve explicit idempotency on retries', async () => {
  const calls = [];
  const fetch = async (url, init) => { calls.push({ url, init }); return ok({ version: 7 }); };
  const a = createClient({ baseUrl: '/api/aitable/', fetch, getHeaders: async () => ({ Authorization: 'Bearer a' }) });
  const b = createClient({ baseUrl: 'https://customer.test/integrations/v1', fetch, getHeaders: () => ({ Authorization: 'Bearer b' }) });
  await a.getTable('one/two');
  await b.getTable('orders');
  assert.equal(calls[0].url, '/api/aitable/tables/one%2Ftwo');
  assert.equal(calls[0].init.headers.get('authorization'), 'Bearer a');
  assert.equal(calls[1].init.headers.get('authorization'), 'Bearer b');
  assert.equal(calls[0].init.redirect, 'error');
  const change = { baseVersion: 7, changes: [{ kind: 'setCell', rowId: 'r', columnKey: 'price', value: 4 }] };
  await a.createChangeSet('orders', change, { idempotencyKey: 'stable-key' });
  await a.createChangeSet('orders', change, { idempotencyKey: 'stable-key' });
  assert.equal(calls[2].init.headers.get('idempotency-key'), 'stable-key');
  assert.equal(calls[2].init.body, calls[3].init.body);
  assert.throws(() => a.getTable('..'), { code: 'invalid_argument' });
});

test('workbench snapshot, redo and Excel APIs preserve resource IDs and typed payloads', async () => {
  const received = [];
  const table = {
    meta: { version: 'tablespec.v2', name: '订单' },
    columns: [{ id: 'c1', key: 'total', title: '金额', type: 'number', format: { widthPx: 180 } }],
    rows: [{ id: 'r1', cells: { total: 125 }, format: { heightPx: 48, cellFormats: { total: { fontWeight: 'bold' } } } }],
    columnOrder: ['c1'], merges: [{ id: 'm1', rowIds: ['r1'], columnIds: ['c1'], columnKeys: ['total'] }],
    view: { frozenRows: 1 }, version: 9,
  };
  const snapshot = { tableId: '订单/一', workspaceId: 'customer-workspace', snapshotVersion: 9, table };
  const preview = { sheets: [{ name: '订单', rowCount: 1, columnCount: 1 }], table, warnings: [] };
  const exported = { filename: '订单.xlsx', contentBase64: 'UEs=', contentType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' };
  const client = createClient({ baseUrl: '/api/aitable', fetch: async (url, init) => {
    received.push({ url, init });
    return ok(url.endsWith('/snapshot') ? snapshot : url.endsWith('/excel/preview') ? preview : url.endsWith('/export-xlsx') ? exported : { changeSetId: 'redo-1' });
  } });
  assert.deepEqual(await client.getTableSnapshot('订单/一'), snapshot);
  assert.deepEqual(await client.createRedoProposal('订单/一', { baseVersion: 9, targetTransactionId: 'undo-8' }, { idempotencyKey: 'redo-key' }), { changeSetId: 'redo-1' });
  assert.deepEqual(await client.previewExcel({ filename: '订单.xlsx', contentBase64: 'UEs=', sheetName: '订单' }), preview);
  assert.deepEqual(await client.exportTableXlsx('订单/一', { snapshotVersion: 9 }), exported);
  const prefix = '/api/aitable/tables/%E8%AE%A2%E5%8D%95%2F%E4%B8%80';
  assert.deepEqual(received.map(({ url }) => url), [`${prefix}/snapshot`, `${prefix}/redo-proposals`, '/api/aitable/excel/preview', `${prefix}/export-xlsx`]);
  assert.equal(received[0].init.method, 'GET');
  assert.equal(received[1].init.headers.get('idempotency-key'), 'redo-key');
  assert.deepEqual(JSON.parse(received[1].init.body), { baseVersion: 9, targetTransactionId: 'undo-8' });
  assert.deepEqual(JSON.parse(received[2].init.body), { filename: '订单.xlsx', contentBase64: 'UEs=', sheetName: '订单' });
  assert.deepEqual(JSON.parse(received[3].init.body), { snapshotVersion: 9 });
  assert.throws(() => client.createRedoProposal('orders', {}, {}), { code: 'invalid_argument' });
});

test('grid operation proposals retain native operation fields and stable idempotency keys', async () => {
  const calls = [];
  const client = createClient({ baseUrl: '/api/aitable', fetch: async (url, init) => { calls.push({ url, init }); return ok({ changeSetId: 'grid-edit' }); } });
  const input = { baseVersion: 9, userIntent: '调整表格', operations: [
    { op: 'format_cells', cells: [{ row_id: 'r1', column_key: 'total' }], format: { fontWeight: 'bold', backgroundColor: '#ffffff' } },
    { op: 'resize_column', target: { by: 'id', value: 'c1' }, width_px: 180 },
    { op: 'rename_column', target: { by: 'id', value: 'c1' }, title: '报价' },
  ] };
  await client.createChangeSet('orders', input, { idempotencyKey: 'native-operation' });
  await client.createChangeSet('orders', input, { idempotencyKey: 'native-operation' });
  assert.equal(calls[0].url, '/api/aitable/tables/orders/change-sets');
  assert.deepEqual(JSON.parse(calls[0].init.body), input);
  assert.equal(calls[0].init.headers.get('idempotency-key'), 'native-operation');
  assert.equal(calls[0].init.body, calls[1].init.body);
});

test('errors retain service details and never turn unauthorized responses into login redirects', async () => {
  const client = createClient({ baseUrl: '/api/aitable', fetch: async () => Response.json({ ok: false, error: { code: 'forbidden', message: 'Access denied', retryable: false, requestId: 'req-denied', details: { scope: 'table:read' } } }, { status: 403 }) });
  await assert.rejects(client.getTable('t'), error => error instanceof AITableError && error.status === 403 && error.requestId === 'req-denied' && error.details.scope === 'table:read');
  const invalid = createClient({ baseUrl: '/api/aitable', fetch: async () => new Response('<html>login</html>', { status: 200 }) });
  await assert.rejects(invalid.getCapabilities(), { code: 'invalid_response' });
});

test('request timeout and caller abort cover asynchronous headers and release work', async () => {
  let calls = 0;
  const client = createClient({ baseUrl: '/api/aitable', timeoutMs: 20, getHeaders: () => new Promise(() => {}), fetch: async () => { calls++; return ok({}); } });
  await assert.rejects(client.getCapabilities(), { code: 'request_timeout', retryable: true });
  assert.equal(calls, 0);
  const controller = new AbortController();
  const slow = createClient({ baseUrl: '/api/aitable', fetch: async (_url, init) => new Promise((_resolve, reject) => init.signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })) });
  const pending = slow.getTable('t', { signal: controller.signal });
  controller.abort();
  await assert.rejects(pending, { code: 'request_cancelled' });
});

test('polling observes external version changes and dispose aborts in-flight reads', async () => {
  let version = 2;
  const events = [];
  const client = createClient({ baseUrl: '/api/aitable', fetch: async () => ok({ version }) });
  const stop = client.subscribeTableEvents('t', { initialVersion: 1, pollIntervalMs: 10, onEvent: event => events.push(event) });
  await new Promise(resolve => setTimeout(resolve, 30));
  version = 3;
  await new Promise(resolve => setTimeout(resolve, 30));
  stop();
  const count = events.length;
  version = 4;
  await new Promise(resolve => setTimeout(resolve, 30));
  assert.equal(events.length, count);
  assert.deepEqual(events.map(event => event.version), [2, 3]);
  assert.equal(events[0].previousVersion, 1);
});

test('Agent SSE decodes fragmented UTF-8, cursor, terminal events and closes stream', async () => {
  let cancelled = false;
  const calls = [];
  const bytes = new TextEncoder().encode('id: 1\r\ndata: {"eventId":"1","runId":"run/1","type":"text_delta","text":"你好"}\r\n\r\ndata: {"eventId":"2","runId":"run/1","type":"completed"}\n\n');
  const stream = new ReadableStream({ start(controller) { for (let index = 0; index < bytes.length; index += 3) controller.enqueue(bytes.slice(index, index + 3)); }, cancel() { cancelled = true; } });
  const transport = createHttpAgentTransport({ baseUrl: '/api/table-agent', fetch: async (url, init) => { calls.push({ url, init }); return new Response(stream, { headers: { 'Content-Type': 'text/event-stream' } }); } });
  const events = [];
  for await (const event of transport.events('run/1', { after: 'event 0' })) events.push(event);
  assert.deepEqual(events.map(event => event.type), ['text_delta', 'completed']);
  assert.equal(events[0].text, '你好');
  assert.equal(calls[0].url, '/api/table-agent/runs/run%2F1/events?after=event+0');
  assert.equal(cancelled, true);
});

test('Agent SSE abort and frame bounds prevent hanging or unbounded server output', async () => {
  const transport = createHttpAgentTransport({ baseUrl: '/agent', fetch: async () => new Response(new ReadableStream({ start(controller) { controller.enqueue(new TextEncoder().encode('data: ' + 'x'.repeat(70000))); } }), { headers: { 'Content-Type': 'text/event-stream' } }) });
  await assert.rejects(async () => { for await (const _event of transport.events('r')) {} }, { code: 'event_too_large' });
  const controller = new AbortController();
  const slow = createHttpAgentTransport({ baseUrl: '/agent', fetch: async () => new Response(new ReadableStream(), { headers: { 'Content-Type': 'text/event-stream' } }) });
  const iterator = slow.events('r', { signal: controller.signal })[Symbol.asyncIterator]();
  const pending = iterator.next();
  controller.abort();
  await assert.rejects(pending, { code: 'request_cancelled' });
});

test('native fetch sends real auth/idempotency headers and JSON to a customer server', async (t) => {
  const received = [];
  const server = createServer(async (request, response) => {
    const chunks = [];
    for await (const chunk of request) chunks.push(chunk);
    const body = Buffer.concat(chunks).toString();
    received.push({ url: request.url, headers: request.headers, body });
    response.setHeader('Content-Type', 'application/json');
    response.setHeader('Connection', 'close');
    response.end(JSON.stringify({ ok: true, requestId: 'native-request', data: { version: 1 } }));
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const client = createClient({ baseUrl: `http://127.0.0.1:${server.address().port}/integrations/v1`, getHeaders: () => ({ Authorization: 'Bearer customer-session' }) });
  const changes = { baseVersion: 1, changes: [{ kind: 'setCell', rowId: 'r1', columnKey: 'quote', value: 105 }] };
  await client.createChangeSet('报价表', changes, { idempotencyKey: 'operation-1' });
  assert.equal(received[0].url, '/integrations/v1/tables/%E6%8A%A5%E4%BB%B7%E8%A1%A8/change-sets');
  assert.equal(received[0].headers.authorization, 'Bearer customer-session');
  assert.equal(received[0].headers['idempotency-key'], 'operation-1');
  assert.deepEqual(JSON.parse(received[0].body), changes);
});

test('protocol mismatch and foreign Agent events are rejected before use', async () => {
  const client = createClient({ baseUrl: '/api/aitable', fetch: async () => ok({ protocolVersion: '2' }) });
  await assert.rejects(client.getCapabilities(), { code: 'incompatible_protocol' });
  const transport = createHttpAgentTransport({ baseUrl: '/agent', fetch: async () => new Response('data: {"runId":"another-run","eventId":"1","type":"completed"}\n\n', { headers: { 'Content-Type': 'text/event-stream' } }) });
  await assert.rejects(async () => { for await (const _event of transport.events('expected-run')) {} }, { code: 'invalid_event' });
});

test('many valid Agent frames in one large network chunk retain per-frame limits', async () => {
  const frame = index => `data: ${JSON.stringify({ eventId: String(index), runId: 'r', type: 'text_delta', text: 'x'.repeat(1024) })}\n\n`;
  const body = Array.from({ length: 140 }, (_unused, index) => frame(index)).join('') + 'data: {"eventId":"done","runId":"r","type":"completed"}\n\n';
  const transport = createHttpAgentTransport({ baseUrl: '/agent', fetch: async () => new Response(body, { headers: { 'Content-Type': 'text/event-stream' } }) });
  let count = 0;
  for await (const _event of transport.events('r')) count++;
  assert.equal(count, 141);
});
