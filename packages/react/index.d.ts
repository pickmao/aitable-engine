import type { ReactElement, ReactNode } from 'react';
import type { AITableClient, AITableError, AgentTransport, CommitReceipt, TableSelection } from '@aitable/client';

export interface AITableProps {
  client: AITableClient;
  tableId: string;
  mode?: 'view' | 'edit';
  height?: number | string;
  locale?: string;
  /** Workbench heading. The host can supply its own product name. */
  title?: string;
  /** Display name supplied by the host; does not change authorization scope. */
  workspaceName?: string;
  /** Host controls such as an account or workspace selector. */
  headerActions?: ReactNode;
  /** Scoped CSS variables, for example { '--aitable-accent': '#2563eb' }. */
  theme?: Record<`--aitable-${string}`, string>;
  features?: { toolbar?: boolean; history?: boolean; navigation?: boolean; importExcel?: boolean; exportExcel?: boolean; createTable?: boolean };
  /** Override the built-in blank-table dialog with the host's creation flow. */
  onCreateTable?: () => void;
  /** Called after choosing an authorized table in the built-in directory. */
  onTableChange?: (tableId: string) => void;
  agent?: AgentTransport;
  onReady?: (event: { tableId: string; version: number }) => void;
  onSelectionChange?: (selection: TableSelection) => void;
  onProposalCreated?: (event: { changeSetId: string }) => void;
  /** Called only after the authenticated service returns a valid durable receipt. */
  onCommitted?: (receipt: CommitReceipt) => void;
  onConflict?: (error: AITableError) => void;
  onError?: (error: AITableError) => void;
}
export function AITable(props: AITableProps): ReactElement;

export interface ChangeSetPreviewProps {
  client: AITableClient;
  changeSetId: string;
  /** When supplied, unrelated proposals are rejected before displaying data. */
  tableId?: string;
  locale?: string;
  canCommit?: boolean;
  onCommitted?: (receipt: CommitReceipt) => void;
  onCancelled?: () => void;
  onConflict?: (error: AITableError) => void;
  onError?: (error: AITableError) => void;
}
export function ChangeSetPreview(props: ChangeSetPreviewProps): ReactElement;

export interface HistoryPanelProps {
  client: AITableClient;
  tableId: string;
  version: number;
  locale?: string;
  canUndo?: boolean;
  onProposalCreated?: (event: { changeSetId: string }) => void;
  onError?: (error: AITableError) => void;
}
export function HistoryPanel(props: HistoryPanelProps): ReactElement;

export interface AgentPanelProps {
  client: AITableClient;
  agent?: AgentTransport;
  tableId: string;
  tableName?: string;
  workspaceName?: string;
  onClose?: () => void;
  snapshotVersion: number;
  selection?: TableSelection;
  locale?: string;
  onProposalCreated?: (event: { changeSetId: string }) => void;
  onError?: (error: AITableError) => void;
}
export function AgentPanel(props: AgentPanelProps): ReactElement;
