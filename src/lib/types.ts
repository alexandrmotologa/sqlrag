export type Dialect = "postgresql" | "mysql";

export type RouteMode =
  | "STRUCTURED_SQL"
  | "UNSTRUCTURED_PGVECTOR"
  | "HYBRID_SQL_PLUS_RAG";

export type GuardDecision =
  | "ALLOWED"
  | "SKIPPED"
  | "BLOCKED_DDL_MUTATION"
  | "BLOCKED_MULTI_STATEMENT"
  | "SQL_TABLE_NOT_ALLOWED"
  | "SQL_COLUMN_NOT_ALLOWED"
  | "SQL_WILDCARD_NOT_ALLOWED"
  | "SQL_SYNTAX_ERROR"
  | "BLOCKED_FORBIDDEN_FUNCTION";

export interface AstGuardResult {
  allowed: boolean;
  decision: GuardDecision;
  reason: string;
  logical_sql: string | null;
  postgres_sql: string | null;
  mysql_sql: string | null;
  referenced_tables: string[];
  limit_applied: number | null;
  limit_clamped: boolean;
  ast_node_type: string | null;
}

export interface SqlExecutionResult {
  executed: boolean;
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  matched_account_ids: string[];
  sql_ms: number;
  error: string | null;
}

export interface VectorChunkHit {
  chunk_id: string;
  account_id: string | null;
  doc_title: string;
  section_ref: string;
  content: string;
  similarity: number;
  scope_type: "ENTITY_SCOPED" | "GLOBAL_POLICY" | "GLOBAL_FALLBACK";
}

export interface CitationBinding {
  account_id: string;
  account_name: string;
  sql_ref: string;
  metric_summary: string;
  contract_ref: string | null;
  verbatim_quote: string | null;
  suggested_credit_pct: number | null;
  suggested_credit_eur: number | null;
}

export interface OutboxProposal {
  id: string;
  account_id: string;
  account_name: string;
  credit_pct: number;
  credit_amount_eur: number;
  sql_citation: string;
  contract_quote: string;
  status: "PENDING_APPROVAL" | "APPROVED" | "REJECTED" | "DISPATCHED";
  operator_note: string | null;
  webhook_status: string | null;
  created_at: string;
  resolved_at: string | null;
}

export interface QueryResponse {
  request_id: string;
  question: string;
  dialect: Dialect;
  route_mode: RouteMode;
  planner_source: "gemini" | "deterministic" | "custom_sql" | "rate_limit_fallback";
  planner_rationale: string;
  ast_guard: AstGuardResult;
  sql_result: SqlExecutionResult;
  vector_hits: VectorChunkHit[];
  vector_ms: number;
  vector_scope_note: string;
  answer_markdown: string;
  citations: CitationBinding[];
  proposed_outbox: OutboxProposal[];
  rate_limit_remaining: number;
  storage_backend: string;
}

export interface SchemaSummary {
  tables: Record<string, string[]>;
  counts: Record<string, number>;
  vector_index: {
    engine: string;
    dimensions: number;
    metric: string;
  };
  sample_accounts: Record<string, unknown>[];
  sample_chunks: {
    chunk_id: string;
    account_id: string | null;
    doc_title: string;
    section_ref: string;
    content: string;
  }[];
  storage_backend: string;
}

export interface AuditLogRow {
  id: string;
  request_id: string;
  question: string;
  dialect: Dialect;
  route_mode: RouteMode;
  decision: GuardDecision;
  block_code: string | null;
  logical_sql: string | null;
  postgres_sql: string | null;
  mysql_sql: string | null;
  sql_ms: number;
  vector_ms: number;
  matched_account_ids: string[];
  sql_row_count: number;
  chunk_count: number;
  answer_summary: string;
  created_at: string;
}

export function getOrCreateSessionKey(): string {
  if (typeof window === "undefined") return "demo-default";
  const key = "sqlrag_session_key";
  const existing = window.localStorage.getItem(key);
  if (existing && existing.trim()) return existing;
  const created = `ws-${crypto.randomUUID().slice(0, 8)}`;
  window.localStorage.setItem(key, created);
  return created;
}
