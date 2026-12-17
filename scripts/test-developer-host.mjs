import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createClient, createHttpAgentTransport, AITableError } from '@aitable/client';
import { createExampleServer } from '../examples/react-self-hosted/server.mjs';

test('customer BFF verifies CSRF, signs its own identity, and Agent runs obey SDK envelopes', async () => {
  const calls = [];
  let tableIds = ['demo-orders'];
  const upstream = http.createServer(async (req, res) => {
    let body = ''; for await (const chunk of req) body += chunk;
    calls.push({ path: req.url, headers: req.headers, body });
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ ok: true, data: { tableId: 'demo-orders', name: 'Quotes', version: 1,
      rowCount: 0, columns: [{ key: 'quote', title: 'Quote', type: 'number' }], capabilities: {} } }));
  });
  await new Promise(resolveReady => upstream.listen(0, '127.0.0.1', resolveReady));
  const source = `http://127.0.0.1:${upstream.address().port}`;
  const origin = 'http://customer.example';
  const app = await createExampleServer({ serveUI: false, secret: 'customer-test-only-secret-with-32-characters',
    engineUrl: source, origin, runtimeDirectory: await mkdtemp(join(tmpdir(), 'aitable-host-test-')),
    authenticate: async () => ({ sub: 'verified-user', tenantId: 'verified-tenant', workspaceId: 'verified-workspace',
      tableIds, scopes: ['table:read', 'change_set:read', 'change_set:write'] }),
    runtime: { run: async ({ emit }) => { emit({ type: 'text_delta', text: 'Customer runtime executed' }); } },
  });
  await new Promise(resolveReady => app.server.listen(0, '127.0.0.1', resolveReady));
  const base = `http://127.0.0.1:${app.server.address().port}`;
  try {
    const sessionResponse = await fetch(`${base}/api/session`);
    const cookie = sessionResponse.headers.get('set-cookie').split(';')[0];
    const session = await sessionResponse.json();
    const unauthenticated = await fetch(`${base}/api/aitable/capabilities`);
    assert.equal(unauthenticated.status, 401);
    const forbidden = await fetch(`${base}/api/aitable/tables`, { method: 'POST', headers: { Cookie: cookie,
      Origin: 'http://attacker.example', 'X-CSRF-Token': session.csrfToken, 'Content-Type': 'application/json' }, body: '{}' });
    assert.equal(forbidden.status, 403); assert.equal(calls.length, 0);
    const client = createClient({ baseUrl: `${base}/api/aitable`, getHeaders: async () => ({ Cookie: cookie,
      Origin: origin, 'X-CSRF-Token': session.csrfToken, 'X-Debug-User-Id': 'attacker' }) });
    await client.getTable('demo-orders');
    const jwt = calls.at(-1).headers.authorization.split(' ')[1];
    const claims = JSON.parse(Buffer.from(jwt.split('.')[1], 'base64url').toString());
    assert.equal(claims.sub, 'verified-user'); assert.equal(claims.tenantId, 'verified-tenant');
    assert.equal(calls.at(-1).headers['x-debug-user-id'], undefined);

    const agent = createHttpAgentTransport({ baseUrl: `${base}/api/table-agent`, getHeaders: async () => ({
      Cookie: cookie, Origin: origin, 'X-CSRF-Token': session.csrfToken }) });
    const input = { tableId: 'demo-orders', message: 'Customer task', snapshotVersion: 1 };
    const run = await agent.start(input, { idempotencyKey: 'customer-run-1' });
    assert.equal((await agent.start(input, { idempotencyKey: 'customer-run-1' })).runId, run.runId);
    await assert.rejects(agent.start({ ...input, message: 'Different task' }, { idempotencyKey: 'customer-run-1' }),
      error => error instanceof AITableError && error.code === 'IDEMPOTENCY_CONFLICT');
    const events = []; for await (const event of agent.events(run.runId)) events.push(event);
    assert.equal(events.at(-1).type, 'completed');
    assert.equal((await agent.get(run.runId)).status, 'completed');
    assert.equal((await agent.cancel(run.runId)).status, 'finished');
    await assert.rejects(agent.start({ ...input, tableId: 'other-orders' }, { idempotencyKey: 'denied-table' }),
      error => error instanceof AITableError);
    tableIds = ['*'];
    const wildcard = await agent.start({ ...input, tableId: 'imported-orders' }, { idempotencyKey: 'wildcard-table' });
    for await (const event of agent.events(wildcard.runId)) assert.equal(event.runId, wildcard.runId);
    assert.equal((await agent.get(wildcard.runId)).runId, wildcard.runId);
    assert.equal((await agent.cancel(wildcard.runId)).status, 'finished');
  } finally {
    await app.close(); upstream.closeAllConnections(); await new Promise(resolveClose => upstream.close(resolveClose));
  }
});
