# @aitable/react

Native React components for a customer-hosted AITable engine. Version `0.1.0` is a local developer integration release; React 19 is the tested peer version. Install the repository-built tarballs; these packages have not been published to the public npm registry. The package contains no SaaS account UI, telemetry, CDN resources, or global client state. Importing it during SSR does not access the browser or make requests.

```tsx
import { useMemo } from 'react';
import { AITable } from '@aitable/react';
import { createClient, createHttpAgentTransport } from '@aitable/client';
import '@aitable/react/styles.css';

export function CustomerTable({ tableId, csrfToken, workspaceName, accountMenu }) {
  const client = useMemo(() => createClient({
    baseUrl: '/api/aitable',
    credentials: 'same-origin',
    getHeaders: async () => ({ 'X-CSRF-Token': csrfToken }),
  }), [csrfToken]);
  const agent = useMemo(() => createHttpAgentTransport({
    baseUrl: '/api/table-agent',
    credentials: 'same-origin',
    getHeaders: async () => ({ 'X-CSRF-Token': csrfToken }),
  }), [csrfToken]);
  return <AITable client={client} tableId={tableId} agent={agent}
    height="100dvh" locale="zh-CN" mode="edit"
    title="AI 表格助手" workspaceName={workspaceName}
    headerActions={accountMenu}
    theme={{ '--aitable-accent': '#2563eb' }}
    onCommitted={(receipt) => console.log(receipt.transactionId)}
    onError={(error) => console.error(error.code)} />;
}
```

The customer backend owns authentication, database credentials, database deployment, and Agent/model credentials. Browser requests use the customer's authenticated API or same-origin proxy. Authentication errors are reported through `onError`; the component never redirects to a vendor login page.

`AITable` includes a workspace shell: a product heading, authorized table directory, open-table tabs, spreadsheet, and optional customer Agent conversation panel. The directory and conversation can be collapsed; narrower screens use overlay panels. Import `@aitable/react/styles.css` once to include the shell, navigation, Agent and grid styles together.

| Prop | Behavior |
| --- | --- |
| `title` | Heading text; defaults to “AI 表格助手” or “AI Table Assistant” for the selected locale. |
| `workspaceName` | Display label in the header, directory and Agent context. It does not select a workspace or change authorization. |
| `headerActions` | Host-supplied React content, such as an existing account menu or workspace selector. The host implements those actions and authentication. |
| `height` | Defaults to `640`; use `"100dvh"` for a page that fills the viewport, or a number for an embedded component. This does not invoke the browser Fullscreen API. |
| `features` | Local switches for `toolbar`, `navigation`, `history`, `createTable`, `importExcel` and `exportExcel`; service permissions still apply. `toolbar: false` hides the product header and editing toolbars. |
| `onCreateTable` | Optional no-argument callback replacing the built-in blank-table dialog with the host's creation flow. Its return value is not used. |
| `onTableChange` | Receives the selected table ID so the host can synchronize routing. |

For a full-page host, remove the page's default margin and give its container `height: 100dvh; min-width: 0; overflow: hidden`. The [self-hosted example](../../examples/react-self-hosted/src/main.tsx) uses this layout, supplies a demo explanation and connection status through `headerActions`, and keeps credentials in its BFF. A customer workspace selector must update its authenticated client/session and table ID; changing `workspaceName` alone changes only the label.

When the current service advertises creation permission, `client.createTable` exists, and edit mode permits it, the directory enables **Create table**. The current protocol exposes that permission through `features.importXlsx` (`table:read` plus `table:create`); `features.createTable: false` disables the action. The default dialog asks for a name and creates a new empty TableSpec with one text column, then refreshes the directory and opens it. Creating a new table is separate from the proposal workflow for edits. The generated table ID must still be allowed by the customer's signed table scope; existing IDs cannot be overwritten.

Pass `onCreateTable={() => openYourCreateFlow()}` to use a host dialog or route instead. That flow calls `client.createTable({ tableId, table })` with the host's schema and updates the `tableId` prop when finished; the callback itself does not create a table or refresh the catalog.

`AITable` uses the full, version-bound workbench snapshot when the service advertises `snapshot` (up to 10,000 rows, 50 columns and 8 MiB); older customer clients retain the 100-row query fallback. Double-click a cell or press Enter/F2 to edit; arrow keys move the selected cell. The original workbench toolbar, A1/range name box, selection statistics, clipboard/cut/paste, row/column selection, drag fill with numeric/date series, formatting, merge/unmerge, structural editing, resizing/auto-fit, personal freezing, find/replace and AND/OR filters with multi-column sorts are reused from the original source. Editing numeric and Boolean columns preserves their types. Empty text is an empty string; “Set to null” explicitly creates a null. Invalid numbers and unsupported structured cell types are not silently converted. Supported editors are text/string, number/numeric/integer/float/decimal, Boolean, and ISO date/datetime columns.

Manual edits create a proposal and load its authoritative difference from the authenticated engine. The user reviews all diff pages, then explicitly approves the displayed revision/digest and saves. A failed commit can retry the same idempotency key. Conflict errors require a new proposal. Local drafts never update the saved grid optimistically. `onCommitted` fires only for a server receipt, and is a page notification; reliable business synchronization belongs in the backend.

The UI intersects `mode="edit"` with table capabilities (`canCreateChangeSet`, `canReviewChangeSet`, `canCommitChangeSet`, `canReadHistory`, `canUndo`, `canRedo`). The engine remains responsible for permission enforcement. The authorized table directory includes search of loaded records, favorites, recent tables and open tabs. Set `features={{ navigation: false }}` to use your own navigation and `onTableChange` to synchronize host routing. Favorites and recent names stay in this component instance; freezing is a local view scoped by client identity and table. Excel import previews a chosen worksheet and creates a new authorized table; it requires table:create and never overwrites an existing table. Export requires table:export and binds the current version. Both buttons follow service capabilities and can be hidden with `features.importExcel`/`features.exportExcel`. Undo and redo always create reviewable proposals; they never directly write data. Polling events mark newer versions for refresh rather than replacing an in-progress draft or proposal.

An optional `AgentTransport` starts customer-owned runs and receives text/progress plus proposal IDs. The conversation shows the table and selection context, actual user messages and replies, and proposal cards. Suggested prompts only fill the composer; Enter sends, Shift+Enter adds a line, and input composition does not submit. Text renders as plain text. “Completed” means the run finished; proposals still need review. The authenticated client validates each proposal's table before opening its server-derived diff. Interrupted runs can recover authoritative status and resume after the last event ID. Unmounting aborts client requests and streams without cancelling a server run; the Cancel button requests server cancellation explicitly. Changing the client, Agent transport or table clears local conversation history and the unsent draft. No table contents are automatically attached to Agent input, only the table ID, snapshot version, selection references, and user message.

`ChangeSetPreview`, `HistoryPanel`, and `AgentPanel` are separately exported for customer drawers and sidebars; see `index.d.ts`. A standalone `AgentPanel` accepts optional `tableName`, `workspaceName` and `onClose`; it still requires the authenticated client, table ID and snapshot version. Styles are scoped to `aitable-` classes. Theme overrides accept only `--aitable-*` CSS custom properties. Multiple components and clients are independent. Changing the table/client or unmounting aborts stale requests and releases subscriptions.

```sh
npm test --workspace @aitable/react
npm pack --workspace @aitable/react
```

The package depends on `@aitable/client@0.1.0`; deploy the matching integration protocol. Do not publish until package names and scope ownership are confirmed.

The compiled original modules and scoped CSS are checked in under `workbench/`; consumers do not need the playground project or a JSX compiler. Maintainers run `npm run sync:workbench` from the repository root to regenerate them. This migration covers spreadsheet interactions and the customer Agent panel; SaaS account/billing/share/forms screens and a Vue wrapper are outside this React package. Imported Excel formulas and chart/pivot metadata retain the original engine limitations.

Licensed under [AGPL-3.0-only](./LICENSE). See [NOTICE](./NOTICE). Build the local tarballs with `npm run pack:developer` from the [workspace root](../../examples/react-self-hosted/README.md).
