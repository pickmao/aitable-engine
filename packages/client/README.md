# @aitable/client

An ESM client for a customer-hosted AITable engine. This package has no React or model SDK dependency. Requests and credentials belong to each client instance; imports perform no network activity and never read browser globals.

```js
import { createClient, AITableError } from '@aitable/client';

const client = createClient({
  baseUrl: '/api/aitable', // BFF proxies this to /integrations/v1 on your engine.
  credentials: 'same-origin',
  getHeaders: async () => ({ 'X-CSRF-Token': customerCsrfToken }),
});
const table = await client.getTable('orders');
const rows = await client.queryTable('orders', {
  columns: ['price'], pageSize: 100, snapshotVersion: table.version,
});
```

The backend must implement protocol version 1 and the `{ok:true,data,requestId}` / `{ok:false,error}` envelope. `baseUrl` is the exact mount; the client does not automatically append `/integrations/v1`. Browser code uses your BFF, while Node.js can use an internal engine URL and request-scoped delegation headers. Database and model credentials stay on your servers.

Create, commit and undo proposal calls require `{idempotencyKey, signal?}`. Persist that key across an uncertain response and retry with the same payload. The SDK never automatically retries a write. Review and commit require the proposal's `revision` and `contentDigest`; your service independently verifies authorization and the current table version.

`subscribeTableEvents(tableId, {onEvent,onError,initialVersion,pollIntervalMs,signal})` uses version polling. Dispose its returned function when a component unmounts. The default interval is 2000 ms; permanent errors stop polling. `AITableError` exposes `code`, `retryable`, `requestId`, `status` and `details` for your own UI. Fetch redirects are rejected so an expired customer session cannot silently redirect to a vendor login.

`createHttpAgentTransport({baseUrl:'/api/table-agent', ...})` implements the optional customer Agent Run protocol: start, get, cancel, and SSE events. SSE checks run identity, limits each frame to 64 KiB, releases streams on cancellation/terminal events, and accepts `after` event cursors. On `event_stream_interrupted`, query the run or reconnect with the last received `eventId`. Losing a stream does not cancel the server task.

Licensed under [AGPL-3.0-only](./LICENSE). See [NOTICE](./NOTICE). Build the local tarballs with `npm run pack:developer` from the [workspace root](../../examples/react-self-hosted/README.md).
