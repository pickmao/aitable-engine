import { AITableError } from './errors.js';
import { createHttp, queryString, requireString, resource } from './http.js';

const MAX_EVENT_BYTES = 65536;
const terminalTypes = new Set(['completed', 'cancelled', 'error']);

function parseEvent(data, id, runId) {
  let event;
  try { event = JSON.parse(data); }
  catch { throw new AITableError({ code: 'invalid_event', message: 'The Agent stream contains invalid JSON', retryable: false }); }
  if (event && typeof event === 'object' && !event.eventId && id) event.eventId = id;
  const validBase = event && event.runId === runId && typeof event.eventId === 'string' && event.eventId.length > 0;
  const validPayload = ({ text_delta: () => typeof event.text === 'string', progress: () => typeof event.message === 'string', proposal: () => typeof event.changeSetId === 'string' && event.changeSetId.length > 0, completed: () => true, cancelled: () => true, error: () => typeof event.code === 'string' && typeof event.message === 'string' && typeof event.retryable === 'boolean' })[event?.type];
  if (!validBase || !validPayload?.()) throw new AITableError({ code: 'invalid_event', message: 'The Agent stream contains an invalid event or a different run identity', retryable: false });
  return event;
}

export function createHttpAgentTransport(options) {
  const http = createHttp(options);
  const runPath = runId => `/runs/${resource(runId, 'runId')}`;
  return Object.freeze({
    start(input, requestOptions) {
      requireString(requestOptions?.idempotencyKey, 'idempotencyKey');
      return http.request('/runs', { ...requestOptions, method: 'POST', body: input });
    },
    get: (runId, requestOptions) => http.request(runPath(runId), requestOptions),
    cancel: (runId, requestOptions) => http.request(`${runPath(runId)}/cancel`, { ...requestOptions, method: 'POST', body: {} }),
    async *events(runId, requestOptions = {}) {
      const { response, scope } = await http.open(`${runPath(runId)}/events${queryString({ after: requestOptions.after })}`, { signal: requestOptions.signal, accept: 'text/event-stream' });
      let reader;
      try {
        if (!response.ok) { await http.unwrap(response, scope); throw new AITableError({ code: 'invalid_response', message: 'Agent stream request failed', status: response.status }); }
        if (!response.headers.get('Content-Type')?.toLowerCase().startsWith('text/event-stream') || !response.body) throw new AITableError({ code: 'invalid_response', message: 'Agent events require a readable text/event-stream response', retryable: false });
        scope.stopTimeout();
        reader = response.body.getReader();
        const decoder = new TextDecoder('utf-8', { fatal: true });
        const encoder = new TextEncoder();
        let buffer = '';
        let lines = [];
        let eventBytes = 0;
        let eventId;
        while (true) {
          const { value, done } = await scope.race(reader.read());
          try { buffer += done ? decoder.decode() : decoder.decode(value, { stream: true }); }
          catch { throw new AITableError({ code: 'invalid_event', message: 'The Agent stream contains invalid UTF-8', retryable: false }); }
          let newline;
          while ((newline = buffer.indexOf('\n')) !== -1) {
            const line = buffer.slice(0, newline).replace(/\r$/, '');
            buffer = buffer.slice(newline + 1);
            if (line === '') {
              if (lines.length) {
                const event = parseEvent(lines.join('\n'), eventId, runId);
                lines = []; eventBytes = 0; eventId = undefined;
                yield event;
                if (terminalTypes.has(event.type)) return;
              } else { eventBytes = 0; eventId = undefined; }
            } else if (!line.startsWith(':')) {
              eventBytes += encoder.encode(line).byteLength + 1;
              if (eventBytes > MAX_EVENT_BYTES) throw new AITableError({ code: 'event_too_large', message: 'Agent event exceeded the 64 KiB frame limit', retryable: false });
              const colon = line.indexOf(':');
              const field = colon < 0 ? line : line.slice(0, colon);
              let content = colon < 0 ? '' : line.slice(colon + 1);
              if (content.startsWith(' ')) content = content.slice(1);
              if (field === 'data') lines.push(content);
              if (field === 'id' && !content.includes('\0')) eventId = content;
            }
          }
          if (encoder.encode(buffer).byteLength + eventBytes > MAX_EVENT_BYTES) throw new AITableError({ code: 'event_too_large', message: 'Agent event exceeded the 64 KiB frame limit', retryable: false });
          if (done) {
            if (buffer || lines.length) throw new AITableError({ code: 'event_stream_interrupted', message: 'The Agent stream ended during an event; resume with its event cursor or query the run', retryable: true });
            throw new AITableError({ code: 'event_stream_interrupted', message: 'The Agent stream ended before a terminal event; resume with its event cursor or query the run', retryable: true });
          }
        }
      } catch (error) { throw scope.error(error); }
      finally {
        if (reader) { try { await reader.cancel(); } catch {} reader.releaseLock(); }
        scope.cleanup();
      }
    },
  });
}
