export type JsonValue = string | number | boolean | null | { [key: string]: JsonValue } | JsonValue[];
export type CellValue = JsonValue;
export interface RequestOptions { signal?: AbortSignal; }
export interface IdempotentRequestOptions extends RequestOptions { idempotencyKey: string; }
export interface ClientOptions {
  /** API mount, e.g. /api/aitable or https://engine.internal/integrations/v1. */
  baseUrl: string;
  fetch?: typeof fetch;
  credentials?: RequestCredentials;
  getHeaders?: () => HeadersInit | Promise<HeadersInit>;
  timeoutMs?: number;
}
export interface ErrorOptions { code?: string; message?: string; retryable?: boolean; status?: number; requestId?: string; details?: unknown; cause?: unknown; }
export class AITableError extends Error {
  constructor(options?: ErrorOptions);
  readonly code: string;
  readonly retryable: boolean;
  readonly status?: number;
  readonly requestId?: string;
  readonly details?: unknown;
}
export interface TableCapabilities {
  canRead?: boolean;
  canCreateChangeSet?: boolean;
  canReviewChangeSet?: boolean;
  canCommitChangeSet?: boolean;
  canReadHistory?: boolean;
  canUndo?: boolean;
  canRedo?: boolean;
  events?: boolean;
  importExcel?: boolean;
  exportExcel?: boolean;
  [key: string]: boolean | undefined;
}
export interface ServiceCapabilities {
  protocolVersion: string;
  features?: Record<string, boolean>;
  limits?: Record<string, number>;
  capabilities?: TableCapabilities;
  [key: string]: unknown;
}
export interface CellBorder { style: 'solid'; widthPx: 1; color: string; }
export interface CellFormat {
  fontFamily?: string | null;
  fontSizePx?: number | null;
  fontWeight?: 'bold' | 'normal' | null;
  fontStyle?: 'italic' | 'normal' | null;
  textColor?: string | null;
  backgroundColor?: string | null;
  horizontalAlign?: 'left' | 'center' | 'right' | null;
  verticalAlign?: 'top' | 'middle' | 'bottom' | null;
  numberFormat?: 'general' | '0' | '0.00' | '#,##0.00' | '0.00%' | 'yyyy-mm-dd' | null;
  wrapText?: boolean | null;
  textDecoration?: Array<'underline' | 'line-through'> | null;
  border?: Partial<Record<'top' | 'right' | 'bottom' | 'left', CellBorder>> | null;
}
export interface ColumnFormat extends CellFormat { widthPx?: number; [key: string]: unknown; }
export interface RowFormat { heightPx?: number; cellFormats?: Record<string, CellFormat>; [key: string]: unknown; }
export interface TableColumn {
  id?: string;
  key: string;
  title: string;
  type: string;
  description?: string;
  writable?: boolean;
  required?: boolean;
  format?: ColumnFormat | null;
  expr?: string;
  result_type?: string;
  [key: string]: unknown;
}
export interface TableDescription { tableId: string; workspaceId?: string; name: string; description?: string; schemaHash?: string; version: number; columns: TableColumn[]; merges?: TableMerge[]; rowCount: number; capabilities: TableCapabilities; }
export interface TableRow { id: string; cells: Record<string, CellValue>; format?: RowFormat | null; [key: string]: unknown; }
export interface TableMerge { id: string; rowIds: string[]; columnIds: string[]; columnKeys?: string[]; }
export interface TableSpec {
  meta: { version: string; name?: string; locale?: string; [key: string]: JsonValue | undefined };
  columns: TableColumn[];
  rows: TableRow[];
  columnOrder?: string[];
  summaries?: JsonValue[];
  merges?: TableMerge[];
  view?: Record<string, JsonValue>;
  version?: number;
  [key: string]: unknown;
}
export interface TableSnapshot { tableId: string; workspaceId: string; snapshotVersion: number; table: TableSpec; }
export interface CreateTableInput { workspaceId?: string; tableId?: string; table: TableSpec; }
export type FilterOperator = 'eq' | 'ne' | 'gt' | 'gte' | 'lt' | 'lte' | 'contains' | 'in' | 'isNull';
export interface TableFilter { columnKey: string; op: FilterOperator; value?: JsonValue; }
export interface TableOrderBy { columnKey: string; direction?: 'asc' | 'desc'; }
export interface QueryTableInput { columns: string[]; filter?: TableFilter | TableFilter[]; orderBy?: TableOrderBy[]; pageSize?: number; cursor?: string; snapshotVersion?: number; }
export interface QueryPage { rows: TableRow[]; snapshotVersion: number; nextCursor?: string | null; }
export type AggregateOperator = 'count' | 'sum' | 'avg' | 'min' | 'max';
export interface AggregateExpression { op: AggregateOperator; columnKey?: string; as?: string; }
export interface AggregateTableInput { aggregates: AggregateExpression[]; groupBy?: string[]; filter?: TableFilter | TableFilter[]; snapshotVersion?: number; }
export interface AggregateResult { items: Array<Record<string, JsonValue>>; snapshotVersion: number; [key: string]: unknown; }
export interface SetCellChange { kind: 'setCell'; rowId: string; columnKey: string; value: CellValue; }
/** Prefer stable IDs for targets so sorting and pagination cannot change their identity. */
export type GridTarget = { by: 'id'; value: string };
export interface GridCellReference { row_id: string; column_key: string; }
export interface GridCellUpdate { target: GridTarget; column_key: string; value: CellValue; }
export type GridOperation =
  | ({ op: 'update_cell' } & GridCellUpdate)
  | { op: 'batch_update'; updates: GridCellUpdate[] }
  | { op: 'add_row'; cells: Record<string, CellValue>; row_id?: string; format?: RowFormat | null; before?: GridTarget; after?: GridTarget }
  | { op: 'delete_row'; target: GridTarget }
  | { op: 'move_row'; target: GridTarget; before?: GridTarget; after?: GridTarget }
  | { op: 'resize_row'; target: GridTarget; height_px: number | null }
  | { op: 'add_column'; column: TableColumn & { id: string }; before?: GridTarget; after?: GridTarget }
  | { op: 'delete_column'; target: GridTarget }
  | { op: 'move_column'; target: GridTarget; before?: GridTarget; after?: GridTarget }
  | { op: 'resize_column'; target: GridTarget; width_px: number | null }
  | { op: 'rename_column'; target: GridTarget; title: string }
  | { op: 'format_cells'; cells: GridCellReference[]; format: CellFormat | null }
  | { op: 'merge_cells'; row_ids: string[]; column_keys: string[]; merge_id?: string }
  | ({ op: 'unmerge_cells' } & ({ merge_id: string; row_ids?: never; column_keys?: never } | { merge_id?: never; row_ids: string[]; column_keys: string[] }));
export type CreateChangeSetInput = { baseVersion: number; userIntent?: string } & (
  | { changes: SetCellChange[]; operations?: never }
  | { changes?: never; operations: GridOperation[] }
);
export interface ChangeSetPreview { totalChanges?: number; [key: string]: unknown; }
export interface ChangeSet {
  changeSetId: string;
  tableId: string;
  baseVersion: number;
  revision: number;
  contentDigest: string;
  status: string;
  preview?: ChangeSetPreview;
  commitReceipt?: CommitReceipt;
  [key: string]: unknown;
}
export interface ChangeSetDiffItem { rowId: string; columnKey: string; before: CellValue; after: CellValue; }
export interface ChangeSetDiff { items: ChangeSetDiffItem[]; total: number; nextCursor?: string | null; }
export interface ReviewChangeSetInput { decision: 'approve' | 'reject'; revision: number; contentDigest: string; }
export interface CommitChangeSetInput { revision: number; contentDigest: string; }
export interface CommitReceipt { tableId: string; changeSetId: string; transactionId: string; version: number; committedAt: string; }
export interface UndoProposalInput { transactionId?: string; targetTransactionId?: string; baseVersion?: number; }
export type RedoProposalInput = UndoProposalInput;
export interface PreviewExcelInput { contentBase64: string; filename: string; sheetName?: string; }
export interface ExcelSheetDescription { name: string; rowCount?: number; columnCount?: number; [key: string]: unknown; }
export interface ExcelPreview { sheets: ExcelSheetDescription[]; table: TableSpec; warnings: string[]; }
export interface ExportTableXlsxInput { snapshotVersion?: number; }
export interface ExcelExport { filename: string; contentBase64: string; contentType: string; }
export interface HistoryItem { transactionId: string; version: number; committedAt: string; summary?: string; actor?: string | Record<string, JsonValue>; [key: string]: unknown; }
export interface HistoryPage { items: HistoryItem[]; total: number; nextCursor?: string | null; }
export interface PageOptions { pageSize?: number; cursor?: string; }
export interface TableVersionEvent { type: 'version_changed'; tableId: string; version: number; previousVersion: number; }
export interface TableEventOptions {
  onEvent: (event: TableVersionEvent) => void;
  onError?: (error: AITableError) => void;
  signal?: AbortSignal;
  initialVersion?: number;
  pollIntervalMs?: number;
}
export interface AITableClient {
  getCapabilities(options?: RequestOptions): Promise<ServiceCapabilities>;
  getTable(tableId: string, options?: RequestOptions): Promise<TableDescription>;
  /** Complete presentation snapshot, including formatting, merges and column order. */
  getTableSnapshot(tableId: string, options?: RequestOptions): Promise<TableSnapshot>;
  listTables(params?: { limit?: number; offset?: number }, options?: RequestOptions): Promise<{ items: TableDescription[]; total: number; nextCursor?: string | null }>;
  createTable(input: CreateTableInput, options?: RequestOptions & { idempotencyKey?: string }): Promise<TableDescription>;
  queryTable(tableId: string, input: QueryTableInput, options?: RequestOptions): Promise<QueryPage>;
  aggregateTable(tableId: string, input: AggregateTableInput, options?: RequestOptions): Promise<AggregateResult>;
  createChangeSet(tableId: string, input: CreateChangeSetInput, options: IdempotentRequestOptions): Promise<ChangeSet>;
  getChangeSet(changeSetId: string, options?: RequestOptions): Promise<ChangeSet>;
  getChangeSetDiff(changeSetId: string, params?: PageOptions, options?: RequestOptions): Promise<ChangeSetDiff>;
  reviewChangeSet(changeSetId: string, input: ReviewChangeSetInput, options?: RequestOptions): Promise<ChangeSet>;
  commitChangeSet(changeSetId: string, input: CommitChangeSetInput, options: IdempotentRequestOptions): Promise<CommitReceipt>;
  cancelChangeSet(changeSetId: string, options?: RequestOptions): Promise<ChangeSet>;
  createUndoProposal(tableId: string, input: UndoProposalInput, options: IdempotentRequestOptions): Promise<ChangeSet>;
  createRedoProposal(tableId: string, input: RedoProposalInput, options: IdempotentRequestOptions): Promise<ChangeSet>;
  previewExcel(input: PreviewExcelInput, options?: RequestOptions): Promise<ExcelPreview>;
  exportTableXlsx(tableId: string, input: ExportTableXlsxInput, options?: RequestOptions): Promise<ExcelExport>;
  getHistory(tableId: string, params?: PageOptions, options?: RequestOptions): Promise<HistoryPage>;
  getTableVersion(tableId: string, options?: RequestOptions): Promise<number>;
  /** Version polling fallback. Disposal also cancels in-flight reads. */
  subscribeTableEvents(tableId: string, options: TableEventOptions): () => void;
}
export function createClient(options: ClientOptions): AITableClient;
export interface TableSelection { rowIds: string[]; columnKeys: string[]; }
export interface AgentRunInput { tableId: string; message: string; conversationId?: string; selection?: TableSelection; snapshotVersion: number; }
export type AgentRunStatus = 'queued' | 'running' | 'completed' | 'cancelled' | 'failed';
export interface AgentRun { runId: string; status: AgentRunStatus; changeSetIds: string[]; lastEventId?: string; conversationId?: string; }
export type AgentEvent = { eventId: string; runId: string } & (
  | { type: 'text_delta'; text: string }
  | { type: 'progress'; message: string }
  | { type: 'proposal'; changeSetId: string }
  | { type: 'completed' }
  | { type: 'cancelled' }
  | { type: 'error'; code: string; message: string; retryable: boolean }
);
export interface AgentTransport {
  start(input: AgentRunInput, options: IdempotentRequestOptions): Promise<{ runId: string; conversationId: string }>;
  events(runId: string, options?: RequestOptions & { after?: string }): AsyncIterable<AgentEvent>;
  get(runId: string, options?: RequestOptions): Promise<AgentRun>;
  cancel(runId: string, options?: RequestOptions): Promise<{ status: 'cancel_requested' | 'finished' }>;
}
export function createHttpAgentTransport(options: ClientOptions): AgentTransport;
