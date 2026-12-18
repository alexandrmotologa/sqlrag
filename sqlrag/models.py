"""Pydantic v2 domain models for sqlrag query planning, AST guards, retrieval, and outbox."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Dialect = Literal["postgresql", "mysql"]
RouteMode = Literal["STRUCTURED_SQL", "UNSTRUCTURED_PGVECTOR", "HYBRID_SQL_PLUS_RAG"]
GuardDecision = Literal[
    "ALLOWED",
    "SKIPPED",
    "BLOCKED_DDL_MUTATION",
    "BLOCKED_MULTI_STATEMENT",
    "SQL_TABLE_NOT_ALLOWED",
    "SQL_COLUMN_NOT_ALLOWED",
    "SQL_WILDCARD_NOT_ALLOWED",
    "SQL_SYNTAX_ERROR",
    "BLOCKED_FORBIDDEN_FUNCTION",
]


class QueryRequest(BaseModel):
    """Inbound natural-language or custom SQL query payload."""

    question: str = Field(..., min_length=1, max_length=600)
    dialect: Dialect = "postgresql"
    custom_sql: str | None = Field(default=None, max_length=4000)
    session_key: str = Field(default="demo-default", min_length=1, max_length=120)
    top_k: int = Field(default=5, ge=1, le=10)
    byok_gemini_key: str | None = Field(default=None, max_length=256)
    skip_audit: bool = False


class AstGuardResult(BaseModel):
    """Outcome of deterministic sqlglot AST verification and dialect transpilation."""

    allowed: bool
    decision: GuardDecision
    reason: str
    logical_sql: str | None = None
    postgres_sql: str | None = None
    mysql_sql: str | None = None
    referenced_tables: list[str] = Field(default_factory=list)
    limit_applied: int | None = None
    limit_clamped: bool = False
    ast_node_type: str | None = None


class SqlExecutionResult(BaseModel):
    """Structured SQL execution result rows and latency metrics."""

    executed: bool
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    matched_account_ids: list[str] = Field(default_factory=list)
    sql_ms: float = 0.0
    error: str | None = None


class VectorChunkHit(BaseModel):
    """Retrieved pgvector document chunk constrained by entity scope."""

    chunk_id: str
    account_id: str | None = None
    doc_title: str
    section_ref: str
    content: str
    similarity: float
    scope_type: Literal["ENTITY_SCOPED", "GLOBAL_POLICY", "GLOBAL_FALLBACK"] = "ENTITY_SCOPED"


class CitationBinding(BaseModel):
    """Verifiable link between a synthesized claim, SQL row cell, and contract quote."""

    account_id: str
    account_name: str
    sql_ref: str
    metric_summary: str
    contract_ref: str | None = None
    verbatim_quote: str | None = None
    suggested_credit_pct: float | None = None
    suggested_credit_eur: float | None = None


class OutboxProposal(BaseModel):
    """Finance/Ops Human Gate SLA credit memo proposal."""

    id: str
    account_id: str
    account_name: str
    credit_pct: float
    credit_amount_eur: float
    sql_citation: str
    contract_quote: str
    status: Literal["PENDING_APPROVAL", "APPROVED", "REJECTED", "DISPATCHED"]
    operator_note: str | None = None
    webhook_status: str | None = None
    created_at: str
    resolved_at: str | None = None


class QueryResponse(BaseModel):
    """Complete dual-plane telemetry response returned to the workbench."""

    request_id: str
    question: str
    dialect: Dialect
    route_mode: RouteMode
    planner_source: Literal["gemini", "deterministic", "custom_sql", "rate_limit_fallback"]
    planner_rationale: str
    ast_guard: AstGuardResult
    sql_result: SqlExecutionResult
    vector_hits: list[VectorChunkHit] = Field(default_factory=list)
    vector_ms: float = 0.0
    vector_scope_note: str = ""
    answer_markdown: str
    citations: list[CitationBinding] = Field(default_factory=list)
    proposed_outbox: list[OutboxProposal] = Field(default_factory=list)
    rate_limit_remaining: int = 8
    storage_backend: str = "sqlite"


class IngestRequest(BaseModel):
    """Custom CSV rows or Markdown contract ingestion request."""

    session_key: str = Field(default="demo-default", min_length=1, max_length=120)
    kind: Literal["accounts_csv", "incidents_csv", "invoices_csv", "contract_markdown"]
    doc_title: str = Field(default="Custom Policy Document", min_length=1, max_length=160)
    account_id: str | None = Field(default=None, max_length=40)
    content: str = Field(..., min_length=1, max_length=20000)


class OutboxActionRequest(BaseModel):
    """Finance/Ops approval or rejection action payload."""

    session_key: str = Field(default="demo-default", min_length=1, max_length=120)
    action: Literal["approve", "reject"]
    operator_note: str = Field(default="", max_length=500)
    webhook_url: str | None = Field(default=None, max_length=500)
