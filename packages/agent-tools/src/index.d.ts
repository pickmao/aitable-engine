import type { AITableClient, AggregateTableInput, CreateChangeSetInput, QueryTableInput, RequestOptions } from '@aitable/client';

export interface AgentTool<TInput = unknown, TOutput = unknown> {
  readonly name: string;
  readonly description: string;
  readonly inputSchema: Readonly<Record<string, unknown>>;
  /** Validates arguments and budgets at execution time, including for direct callers. */
  execute(input: TInput, options?: RequestOptions): Promise<TOutput>;
}
export interface AgentToolOptions {
  client: AITableClient;
  tableIds: string[];
  profile?: 'propose';
  /** Grid operations count cumulative unique affected rows, columns and cells. */
  limits?: { maxRows?: number; maxColumns?: number; maxBytes?: number };
}
export type DescribeTableToolInput = { tableId: string };
export type QueryTableToolInput = QueryTableInput & { tableId: string };
export type AggregateTableToolInput = AggregateTableInput & { tableId: string };
/** Exactly one of changes or operations; both paths create a proposal awaiting human review. */
export type CreateChangeSetToolInput = CreateChangeSetInput & { tableId: string; idempotencyKey: string };
export type ChangeSetToolInput = { changeSetId: string };
/** Exactly six read/proposal tools. There is no approval, commit, SQL or direct-write tool. */
export function createAgentTools(options: AgentToolOptions): readonly AgentTool[];
