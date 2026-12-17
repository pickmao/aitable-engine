import { AITableError } from './errors.js';

export function requireString(value, name) {
  if (typeof value !== 'string' || !value.trim() || value === '.' || value === '..') throw new AITableError({ code: 'invalid_argument', message: `${name} must be a non-empty identifier`, retryable: false });
  return value;
}

export const resource = (value, name = 'id') => encodeURIComponent(requireString(value, name));

export function queryString(input = {}) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(input)) if (value !== undefined && value !== null) query.set(key, String(value));
  return query.size ? `?${query}` : '';
}

export function abortScope(signal, timeoutMs) {
  const controller = new AbortController();
  let cause;
  let rejectAbort;
  const aborted = new Promise((_resolve, reject) => { rejectAbort = reject; });
  // A scope may already be aborted before its first race attaches.
  aborted.catch(() => {});
  const abort = (timeout = false) => {
    if (cause) return;
    cause = new AITableError({ code: timeout ? 'request_timeout' : 'request_cancelled', message: timeout ? 'The request timed out' : 'The request was cancelled', retryable: timeout });
    controller.abort(cause);
    rejectAbort(cause);
  };
  const onAbort = () => abort();
  signal?.addEventListener('abort', onAbort, { once: true });
  if (signal?.aborted) abort();
  let timer = setTimeout(() => abort(true), timeoutMs);
  return {
    signal: controller.signal,
    race(promise) { return cause ? Promise.reject(cause) : Promise.race([promise, aborted]); },
    stopTimeout() { clearTimeout(timer); timer = undefined; },
    cleanup() { clearTimeout(timer); signal?.removeEventListener('abort', onAbort); },
    error(error) {
      if (cause) return cause;
      if (error instanceof AITableError) return error;
      return new AITableError({ code: 'network_error', message: 'The service could not be reached', retryable: true, cause: error });
    },
  };
}

export function createHttp(options) {
  if (!options || typeof options.baseUrl !== 'string' || !options.baseUrl.trim()) throw new AITableError({ code: 'invalid_argument', message: 'baseUrl is required', retryable: false });
  const baseUrl = options.baseUrl.replace(/\/+$/, '');
  if (/[?#]/.test(baseUrl) || /^\/\//.test(baseUrl) || (!baseUrl.startsWith('/') && !/^https?:\/\//i.test(baseUrl))) throw new AITableError({ code: 'invalid_argument', message: 'baseUrl must be an HTTP URL or an absolute application path without a query or fragment', retryable: false });
  if (/^https?:/i.test(baseUrl)) {
    const parsed = new URL(baseUrl);
    if (parsed.username || parsed.password) throw new AITableError({ code: 'invalid_argument', message: 'Supply credentials through getHeaders, not baseUrl', retryable: false });
  }
  const fetchImpl = options.fetch ?? globalThis.fetch;
  if (typeof fetchImpl !== 'function') throw new AITableError({ code: 'invalid_argument', message: 'Provide a fetch implementation', retryable: false });
  const timeoutMs = options.timeoutMs ?? 30000;
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) throw new AITableError({ code: 'invalid_argument', message: 'timeoutMs must be a positive number', retryable: false });

  async function open(path, { method = 'GET', body, signal, idempotencyKey, accept = 'application/json' } = {}) {
    if (idempotencyKey !== undefined) requireString(idempotencyKey, 'idempotencyKey');
    const scope = abortScope(signal, timeoutMs);
    try {
      const customHeaders = await scope.race(Promise.resolve().then(() => options.getHeaders?.()));
      const headers = new Headers(customHeaders);
      headers.set('Accept', accept);
      if (body !== undefined) headers.set('Content-Type', 'application/json');
      if (idempotencyKey !== undefined) headers.set('Idempotency-Key', idempotencyKey);
      const response = await scope.race(Promise.resolve().then(() => fetchImpl(`${baseUrl}${path}`, {
        method, headers, body: body === undefined ? undefined : JSON.stringify(body),
        credentials: options.credentials ?? 'same-origin', signal: scope.signal, redirect: 'error',
      })));
      return { response, scope };
    } catch (error) {
      scope.cleanup();
      throw scope.error(error);
    }
  }

  async function unwrap(response, scope) {
    let envelope;
    try { envelope = await scope.race(response.json()); }
    catch (error) {
      if (error instanceof AITableError) throw error;
      throw new AITableError({ code: 'invalid_response', message: 'The service returned an invalid JSON envelope', retryable: response.status >= 500, status: response.status, requestId: response.headers.get('X-Request-Id'), cause: error });
    }
    if (envelope?.ok === false && envelope.error && typeof envelope.error.code === 'string') {
      throw new AITableError({ ...envelope.error, requestId: envelope.error.requestId ?? envelope.requestId ?? response.headers.get('X-Request-Id'), status: response.status });
    }
    if (!response.ok || envelope?.ok !== true || !Object.hasOwn(envelope, 'data')) throw new AITableError({ code: 'invalid_response', message: 'The service returned an invalid response envelope', retryable: response.status >= 500, status: response.status, requestId: envelope?.requestId ?? response.headers.get('X-Request-Id') });
    return envelope.data;
  }

  return {
    open, unwrap,
    async request(path, requestOptions) {
      const { response, scope } = await open(path, requestOptions);
      try { return await unwrap(response, scope); }
      catch (error) { throw scope.error(error); }
      finally { scope.cleanup(); }
    },
  };
}
