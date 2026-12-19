# sqlrag Architecture

`sqlrag` is a dual-plane query router built with Python 3.12 (FastAPI), Next.js (TypeScript), and PostgreSQL with `pgvector`. It answers questions that span structured relational metrics and unstructured contract clauses in a single grounded pipeline.

## Ecosystem Positioning (Zero Overlap)

Related companion tools solve narrower problems:
- [queryproof](https://github.com/alexandrmotologa/queryproof) (Go): Verifies and falsifies Text-to-SQL outputs against warehouse schemas without `pgvector` retrieval or PostgreSQL/MySQL live dual-dialect routing.
- [querylens](https://github.com/alexandrmotologa/querylens) (Java/Netty): Inspects PostgreSQL wire-protocol traffic for N+1 anti-patterns.
- [sqlloom](https://github.com/alexandrmotologa/sqlloom) (Go): Implements a PostgreSQL 3.0 wire-protocol storage engine.
- [dblens](https://github.com/alexandrmotologa/dblens): Terminal database client and virtualized data grid.
- [ragdoctor](https://github.com/alexandrmotologa/ragdoctor) (Python): Audits static document corpora for contradictions and dead chunks.
- [ragfuzz](https://github.com/alexandrmotologa/ragfuzz) (Go): Adversarial fuzzer for RAG pipelines.
- [temporag](https://github.com/alexandrmotologa/temporag): Bi-temporal `tstzrange` and `pgvector` retrieval for effective-dated policies.
- [tenantrag](https://github.com/alexandrmotologa/tenantrag): Multi-tenant RBAC and PostgreSQL RLS `pgvector` + `tsvector` RRF gateway.

`sqlrag` connects both worlds: it plans structured SQL queries, validates them deterministically through `sqlglot` AST rules across PostgreSQL and MySQL dialects, executes the safe SQL, extracts the exact returned entity IDs, filters `pgvector` cosine similarity search strictly to those IDs, and merges table cells with verbatim contract quotes.

## Request Lifecycle

```text
User Question + Dialect (postgresql | mysql)
        |
        v
[1] Intent Planner (planner.py)
    Classifies query into:
      - STRUCTURED_SQL
      - UNSTRUCTURED_PGVECTOR
      - HYBRID_SQL_PLUS_RAG
        |
        +------------------------------+
        |                              |
        v (SQL / HYBRID)               v (PGVECTOR / HYBRID)
[2] sqlglot AST Guard           [4] Entity-Scoped pgvector Retriever
    - Single statement check        - Embeds question (384-dim unit vector)
    - SELECT / WITH allowlist       - Filters WHERE account_id = ANY(ids)
    - Table + column allowlist      - HNSW cosine distance (<=>)
    - Inject/cap LIMIT <= 100       - Zero-row guard skips account chunks
    - Dual-dialect preview (PG/MySQL)  when SQL returns 0 rows
        |                              |
        v                              |
[3] Parameterized Execution            |
    - PostgreSQL RPC / SQLite WAL      |
    - Extracts matched account_ids ----+
        |
        v
[5] Grounded Synthesizer (synthesizer.py)
    - Binds numeric totals to [SQL: table.row]
    - Binds policy terms to verbatim substrings from pgvector chunks
    - Proposes Finance/Ops SLA Credit Memo in Outbox (Human Gate)
```

## Persistence Modes

1. **PostgreSQL + `pgvector` (Supabase Postgres)**:
   - Uses isolated `sqlrag_*` tables in `public` protected by Row-Level Security and an internal header secret (`sqlrag_internal.verify_server_secret()`).
   - Stores 384-dimensional embeddings in `sqlrag_doc_chunks.embedding` indexed with `HNSW (vector_cosine_ops)`.
   - Executes validated SQL through `public.exec_sqlrag_readonly` with a `500 ms` statement timeout.
2. **SQLite WAL (Local Development and Automated Tests)**:
   - Mirrors the exact relational schema (`sqlrag_accounts`, `sqlrag_subscriptions`, `sqlrag_invoices`, `sqlrag_incidents`, `sqlrag_doc_chunks`, `sqlrag_audit_log`, `sqlrag_outbox`, `sqlrag_rate_limits`).
   - Evaluates cosine similarity directly on stored 384-dimensional vectors so local runs and `pytest` require zero external services.
