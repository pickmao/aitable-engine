import http from 'node:http';
import { createHmac, randomBytes, randomUUID, timingSafeEqual } from 'node:crypto';
import { readFile, mkdir, writeFile, rename, readdir } from 'node:fs/promises';
import { dirname, resolve, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createClient } from '@aitable/client';
import { createAgentTools } from '@aitable/agent-tools';

const here = dirname(fileURLToPath(import.meta.url));
const USER_SCOPES = ['table:read', 'table:create', 'table:export', 'change_set:read',
  'change_set:write', 'change_set:review', 'change_set:commit'];
const AGENT_SCOPES = ['table:read', 'change_set:read', 'change_set:write'];
const MAX_BODY = 8 * 1024 * 1024;
const allowsTable = (user, tableId) => user.tableIds.includes('*') || user.tableIds.includes(tableId);

export function signDelegation(claims, secret) {
  const encode = value => Buffer.from(JSON.stringify(value)).toString('base64url');
  const body = `${encode({ alg: 'HS256', typ: 'JWT' })}.${encode(claims)}`;
  return `${body}.${createHmac('sha256', secret).update(body).digest('base64url')}`;
}

async function readJson(req) {
  const chunks = []; let length = 0;
  for await (const chunk of req) {
    length += chunk.length;
    if (length > MAX_BODY) throw Object.assign(new Error('Request body too large'), { status: 413 });
    chunks.push(chunk);
  }
  try { return JSON.parse(Buffer.concat(chunks).toString() || '{}'); }
  catch { throw Object.assign(new Error('Invalid JSON body'), { status: 400 }); }
}

function json(res, status, value) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(value));
}

function apiJson(res, status, value) {
  const requestId = randomUUID();
  json(res, status, status < 400 ? { ok: true, data: value, requestId } : {
    ok: false, error: { code: status === 401 ? 'UNAUTHENTICATED' : status === 403 ? 'FORBIDDEN' :
      status === 404 ? 'NOT_FOUND' : status === 409 ? 'IDEMPOTENCY_CONFLICT' : 'INVALID_INPUT',
      message: String(value.error ?? 'Customer Agent request failed'), retryable: false, requestId },
  });
}

function equal(a, b) {
  const left = Buffer.from(String(a || '')); const right = Buffer.from(String(b || ''));
  return left.length === right.length && timingSafeEqual(left, right);
}

export async function createExampleServer(options = {}) {
  const secret = options.secret ?? process.env.AITABLE_DEVELOPER_JWT_SECRET;
  if (!secret || secret.length < 32) throw new Error('AITABLE_DEVELOPER_JWT_SECRET must contain at least 32 characters.');
  const port = Number(options.port ?? process.env.PORT ?? 9031);
  const origin = options.origin ?? process.env.APP_ORIGIN ?? `http://127.0.0.1:${port}`;
  const engineUrl = options.engineUrl ?? process.env.AITABLE_ENGINE_URL ?? 'http://127.0.0.1:8000/integrations/v1';
  const issuer = process.env.AITABLE_DEVELOPER_JWT_ISSUER ?? 'customer-app';
  const audience = process.env.AITABLE_DEVELOPER_JWT_AUDIENCE ?? 'aitable-engine';
  const sessionVersion = Number(process.env.AITABLE_DEVELOPER_JWT_SESSION_VERSION ?? 1);
  const runtimeDirectory = options.runtimeDirectory ?? process.env.AGENT_RUN_DIRECTORY ?? join(here, '.runtime', 'runs');
  const production = process.env.NODE_ENV === 'production';
  const authModule = process.env.CUSTOMER_AUTH_MODULE;
  const authenticate = options.authenticate ?? (authModule ? (await import(pathToFileURL(resolve(authModule)).href)).authenticate : null);
  if (production && !authenticate) throw new Error('Production requires CUSTOMER_AUTH_MODULE implementing your own login and authorization.');
  const runtimeModule = process.env.CUSTOMER_AGENT_MODULE;
  const runtime = options.runtime ?? await import(pathToFileURL(runtimeModule ? resolve(runtimeModule) : join(here, 'customer-agent.mjs')).href);
  if (typeof runtime.run !== 'function') throw new Error('CUSTOMER_AGENT_MODULE must export run(context).');
  const vite = options.serveUI === false || production ? null : await (await import('vite')).createServer({
    root: here, server: { middlewareMode: true, hmr: false }, appType: 'spa',
  });
  const sessions = new Map(); const runs = new Map(); const active = new Map();
  await mkdir(runtimeDirectory, { recursive: true });
  const persist = async run => {
    const target = join(runtimeDirectory, `${run.runId}.json`);
    const temp = `${target}.${randomUUID()}.tmp`;
    await writeFile(temp, JSON.stringify(run), { mode: 0o600 });
    await rename(temp, target);
  };
  for (const name of await readdir(runtimeDirectory)) {
    if (!/^run_[a-f0-9-]+\.json$/.test(name)) continue;
    const run = JSON.parse(await readFile(join(runtimeDirectory, name), 'utf8'));
    if (run.status === 'queued' || run.status === 'running') {
      run.status = 'failed'; run.events.push({ eventId: String(run.events.length + 1), runId: run.runId,
        type: 'error', code: 'INTERRUPTED', message: 'Customer Agent restarted. Review any existing proposal before retrying.', retryable: false });
      await persist(run);
    }
    runs.set(run.runId, run);
  }
  async function identity(req, res, createSession = false) {
    let user;
    if (authenticate) user = await authenticate(req);
    else user = { sub: 'demo-owner', tenantId: 'demo-customer', workspaceId: 'demo-workspace', tableIds: ['*'], scopes: USER_SCOPES };
    if (!user || !user.sub || !user.tenantId || !user.workspaceId || !Array.isArray(user.scopes) || !Array.isArray(user.tableIds)) {
      throw Object.assign(new Error('Customer authentication required'), { status: 401 });
    }
    const cookie = String(req.headers.cookie || '').split(';').map(value => value.trim()).find(value => value.startsWith('aitable-demo-session='));
    let session = cookie && sessions.get(cookie.slice('aitable-demo-session='.length));
    const owner = JSON.stringify([issuer, user.tenantId, user.sub]);
    if (session && (session.owner !== owner || session.expires < Date.now())) session = null;
    if (!session && createSession) {
      const id = randomBytes(24).toString('hex');
      session = { owner, csrf: randomBytes(24).toString('hex'), expires: Date.now() + 3600_000 };
      sessions.set(id, session);
      res.setHeader('Set-Cookie', `aitable-demo-session=${id}; Path=/; HttpOnly; SameSite=Strict${production ? '; Secure' : ''}`);
    }
    if (!session) throw Object.assign(new Error('Initialize your customer session first'), { status: 401 });
    if (!['GET', 'HEAD'].includes(req.method)) {
      if (req.headers.origin !== origin || !equal(req.headers['x-csrf-token'], session.csrf)) {
        throw Object.assign(new Error('Request origin or CSRF token rejected'), { status: 403 });
      }
    }
    return { user, owner, session };
  }
  function token(user, actorType = 'user') {
    const now = Math.floor(Date.now() / 1000);
    return signDelegation({ iss: issuer, aud: audience, sub: user.sub, tenantId: user.tenantId,
      workspaceId: user.workspaceId, tableIds: user.tableIds,
      scopes: actorType === 'agent' ? user.scopes.filter(value => AGENT_SCOPES.includes(value)) : user.scopes,
      actorType, delegatedBy: actorType === 'agent' ? user.sub : undefined,
      sessionVersion, iat: now, exp: now + 300, jti: randomUUID(),
    }, secret);
  }
  function scopedClient(user, actorType) {
    return createClient({ baseUrl: engineUrl, getHeaders: async () => ({ Authorization: `Bearer ${token(user, actorType)}` }) });
  }
  const server = http.createServer(async (req, res) => {
    try {
      const url = new URL(req.url, origin);
      if (url.pathname === '/api/session' && req.method === 'GET') {
        const { session } = await identity(req, res, true);
        return json(res, 200, { csrfToken: session.csrf });
      }
      if (url.pathname.startsWith('/api/aitable/')) {
        const { user } = await identity(req, res);
        const path = url.pathname.slice('/api/aitable'.length);
        if (!/^\/(capabilities|excel\/preview|tables(?:\/[^/]+(?:\/(?:snapshot|query|aggregate|change-sets|undo-proposals|redo-proposals|export-xlsx|history|events))?)?|change-sets\/[^/]+(?:\/(?:diff|review|commit|cancel))?)$/.test(path)) {
          return json(res, 404, { error: 'Unsupported proxy route' });
        }
        const payload = ['GET', 'HEAD'].includes(req.method) ? undefined : JSON.stringify(await readJson(req));
        const upstream = await fetch(`${engineUrl.replace(/\/$/, '')}${path}${url.search}`, {
          method: req.method, headers: { Authorization: `Bearer ${token(user)}`, 'Content-Type': 'application/json',
            ...(req.headers['idempotency-key'] ? { 'Idempotency-Key': String(req.headers['idempotency-key']) } : {}) },
          body: payload, signal: AbortSignal.timeout(45000),
        });
        res.writeHead(upstream.status, { 'Content-Type': upstream.headers.get('content-type') ?? 'application/json', 'Cache-Control': 'no-store' });
        res.end(Buffer.from(await upstream.arrayBuffer())); return;
      }
      if (url.pathname.startsWith('/api/table-agent/')) {
        const { user, owner } = await identity(req, res);
        const path = url.pathname.slice('/api/table-agent'.length);
        if (path === '/runs' && req.method === 'POST') {
          const input = await readJson(req); const key = req.headers['idempotency-key'];
          if (typeof key !== 'string' || key.length < 1 || key.length > 200 || typeof input.message !== 'string' || input.message.length > 16000 || typeof input.tableId !== 'string' || !input.tableId || !allowsTable(user, input.tableId)) {
            return apiJson(res, 400, { error: 'Invalid Agent input or table outside your authorization' });
          }
          const client = scopedClient(user, 'agent');
          await client.getTable(input.tableId);
          const digest = JSON.stringify([input.tableId, input.message, input.selection ?? null, input.snapshotVersion, input.conversationId ?? null]);
          const existing = [...runs.values()].find(run => run.owner === owner && run.key === key);
          if (existing) {
            if (existing.digest !== digest) return apiJson(res, 409, { error: 'Idempotency key has different input' });
            return apiJson(res, 200, { runId: existing.runId, conversationId: existing.conversationId });
          }
          const run = { runId: `run_${randomUUID()}`, conversationId: `conversation_${randomUUID()}`, owner, key, digest,
            status: 'queued', tableId: input.tableId, events: [], changeSetIds: [] };
          runs.set(run.runId, run); await persist(run);
          const controller = new AbortController(); active.set(run.runId, controller);
          let chain = Promise.resolve();
          const emit = event => {
            if (controller.signal.aborted) return;
            if (!['text_delta', 'progress', 'proposal'].includes(event.type)) throw new Error('Invalid runtime event');
            if (run.events.length > 5000) throw new Error('Agent event budget exceeded');
            if (event.type === 'proposal') run.changeSetIds.push(event.changeSetId);
            run.events.push({ ...event, eventId: String(run.events.length + 1), runId: run.runId });
            chain = chain.then(() => persist(run));
          };
          void (async () => {
            run.status = 'running'; await persist(run);
            try {
              const tools = createAgentTools({ client, tableIds: [input.tableId], profile: 'propose',
                limits: { maxRows: 100, maxColumns: 20, maxBytes: 65536 } });
              await runtime.run({ ...input, tools, signal: controller.signal, emit });
              run.status = controller.signal.aborted ? 'cancelled' : 'completed';
              run.events.push({ type: run.status, eventId: String(run.events.length + 1), runId: run.runId });
            } catch (error) {
              run.status = controller.signal.aborted ? 'cancelled' : 'failed';
              run.events.push({ type: run.status === 'cancelled' ? 'cancelled' : 'error',
                code: 'CUSTOMER_AGENT_ERROR', message: controller.signal.aborted ? 'Run cancelled' : String(error.message),
                retryable: false, eventId: String(run.events.length + 1), runId: run.runId });
            } finally { await chain; await persist(run); active.delete(run.runId); }
          })().catch(() => { active.delete(run.runId); });
          return apiJson(res, 202, { runId: run.runId, conversationId: run.conversationId });
        }
        const match = path.match(/^\/runs\/(run_[a-f0-9-]+)(?:\/(events|cancel))?$/);
        const run = match && runs.get(match[1]);
        if (!run || run.owner !== owner || !allowsTable(user, run.tableId)) return apiJson(res, 404, { error: 'Run not found' });
        // Permissions are checked again after reconnect or logout/revocation.
        await scopedClient(user, 'agent').getTable(run.tableId);
        if (!match[2] && req.method === 'GET') {
          return apiJson(res, 200, { runId: run.runId, status: run.status, changeSetIds: run.changeSetIds,
            lastEventId: run.events.at(-1)?.eventId });
        }
        if (match[2] === 'cancel' && req.method === 'POST') {
          const controller = active.get(run.runId); controller?.abort();
          return apiJson(res, 200, { status: controller ? 'cancel_requested' : 'finished' });
        }
        if (match[2] === 'events' && req.method === 'GET') {
          let offset = Number(url.searchParams.get('after') || 0);
          if (!Number.isSafeInteger(offset) || offset < 0 || offset > run.events.length) return apiJson(res, 400, { error: 'Invalid event cursor' });
          res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no' });
          let timer;
          const send = () => {
            for (const event of run.events.slice(offset)) { res.write(`id: ${event.eventId}\ndata: ${JSON.stringify(event)}\n\n`); offset++; }
            if (!['queued', 'running'].includes(run.status)) { clearInterval(timer); res.end(); }
          };
          timer = setInterval(send, 100); send();
          res.on('close', () => clearInterval(timer)); return;
        }
        return apiJson(res, 405, { error: 'Method not allowed' });
      }
      if (vite) return vite.middlewares(req, res, () => json(res, 404, { error: 'Not found' }));
      if (options.serveUI === false) return json(res, 404, { error: 'Not found' });
      const pathname = decodeURIComponent(url.pathname);
      const file = resolve(here, 'dist', pathname === '/' ? 'index.html' : `.${pathname}`);
      const root = resolve(here, 'dist');
      if (!file.startsWith(`${root}/`) && !file.startsWith(`${root}\\`) && file !== join(root, 'index.html')) return json(res, 404, { error: 'Not found' });
      const mime = file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : file.endsWith('.png') ? 'image/png' : 'text/html';
      res.writeHead(200, { 'Content-Type': mime, 'Content-Security-Policy': "default-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'" });
      res.end(await readFile(file));
    } catch (error) {
      if (res.headersSent) { res.end(); return; }
      json(res, error.status ?? 500, { ok: false, error: { code: error.code ?? 'HOST_ERROR', message: String(error.message), retryable: false, requestId: randomUUID() } });
    }
  });
  return { server, port, async close() {
    for (const controller of active.values()) controller.abort();
    await vite?.close();
    server.closeAllConnections();
    if (server.listening) await new Promise((resolveClose, reject) => server.close(error => error ? reject(error) : resolveClose()));
  } };
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const app = await createExampleServer();
  app.server.listen(app.port, '127.0.0.1', () => process.stdout.write(`Customer example: http://127.0.0.1:${app.port}\n`));
  for (const event of ['SIGINT', 'SIGTERM']) process.once(event, async () => { await app.close(); process.exit(0); });
}
