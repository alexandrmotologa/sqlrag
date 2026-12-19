<p align="center">
  <img src="docs/images/logo.png?raw=true" alt="sqlrag Logo" width="130" style="border-radius: 24px;" />
</p>

<h1 align="center">sqlrag</h1>

<p align="center">
  <strong>Dual-Plane Hybrid Query Router: AST-Verified Read-Only SQL (PostgreSQL &amp; MySQL) + Entity-Scoped pgvector RAG</strong>
</p>

<p align="center">
  <a href="https://sqlrag-two.vercel.app"><img src="https://img.shields.io/badge/Live%20Workbench-sqlrag--two.vercel.app-0F766E?style=flat-square" alt="Live Workbench" /></a>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Next.js-15-000000?style=flat-square&logo=next.js&logoColor=white" alt="Next.js 15" />
  <img src="https://img.shields.io/badge/pgvector-HNSW-336791?style=flat-square&logo=postgresql&logoColor=white" alt="pgvector HNSW" />
  <img src="https://img.shields.io/badge/License-MIT-2563EB?style=flat-square" alt="MIT License" />
</p>

<p align="center">
  <img src="docs/images/sqlrag_demo.gif?raw=true" alt="sqlrag Live Dual-Plane Workbench Demo" width="900" />
</p>

`sqlrag` routes natural-language business questions across structured relational tables and unstructured contract documents in one execution trace. It validates every SQL query through `sqlglot` AST rules across PostgreSQL and MySQL dialects, executes the safe `SELECT` query, scopes `pgvector` cosine retrieval strictly to the returned `account_id` rows, and binds every number and SLA clause side by side.

## Problem and Design

Standard RAG pipelines struggle when a question requires both relational math and unstructured policy text, such as:

> "Which German accounts logged more than 2 P1 incidents in Q4, what ARR is at risk, and what SLA credit applies in their contract?"

- Vector search alone guesses or drops aggregations like `COUNT`, `SUM`, and `GROUP BY`.
- Text-to-SQL alone retrieves numeric metrics (`4 incidents`, `EUR 210,000.00 ARR`) without reading SLA clauses stored in contract documents.
- Unchecked LLM-generated SQL exposes databases to `DROP`/`UPDATE`/`DELETE` mutations, stacked queries, `SELECT *` table dumps, and dialect mismatches between PostgreSQL and MySQL.

`sqlrag` resolves all three in a split execution pipeline:

1. **Intent Planner (`sqlrag/planner.py`)**: Classifies each prompt into `STRUCTURED_SQL`, `UNSTRUCTURED_PGVECTOR`, or `HYBRID_SQL_PLUS_RAG` using Gemini when configured or deterministic schema rules when offline or rate-capped.
2. **Deterministic `sqlglot` AST Guard (`sqlrag/sql_guard.py`)**: Rejects stacked multi-statement injections, blocks DDL/DML, `SELECT *` wildcards (`SQL_WILDCARD_NOT_ALLOWED`), dangerous functions (`pg_sleep`, `dblink`), and system catalogs (`pg_catalog`, `information_schema`, `sqlrag_internal`), verifies table and CTE column allowlists (`accounts`, `subscriptions`, `invoices`, `incidents`), enforces `LIMIT <= 100`, and produces live PostgreSQL (`STRING_AGG`, `ILIKE`) and MySQL (`GROUP_CONCAT`, `LOWER() LIKE LOWER()`) transpilation previews.
3. **Entity-Scoped `pgvector` Retrieval (`sqlrag/retriever.py`, `sqlrag/storage.py`)**: Extracts deduplicated `account_id` keys from the SQL result set and runs cosine similarity (`<=>` on a 384-dimensional HNSW index in Supabase PostgreSQL) constrained to `WHERE account_id = ANY(matched_ids)`. If the SQL branch returns zero rows in hybrid mode, tenant chunks are skipped to prevent cross-account leakage.
4. **Grounded Synthesizer and Human Gate (`sqlrag/synthesizer.py`)**: Deduplicates ARR per account, evaluates tiered SLA incident thresholds (`2 P1 -> 5%`, `> 2 P1 -> 20%`, or `0%` below clause thresholds), binds metrics to `[SQL: row_N]` and verbatim contract quotes, and queues credit memo proposals (`sqlrag_outbox`) for explicit Finance/Ops approval and optional SSRF-guarded, HMAC-SHA256 signed webhook dispatch.

## Ecosystem Positioning (Zero Overlap)

`sqlrag` solves dual-plane SQL + vector routing without duplicating companion projects:

| Project | Stack | Focus | Overlap with `sqlrag` |
| --- | --- | --- | --- |
| [queryproof](https://github.com/alexandrmotologa/queryproof) | Go + React | Text-to-SQL warehouse falsification | No `pgvector`, no dual-dialect PG/MySQL RAG fusion |
| [querylens](https://github.com/alexandrmotologa/querylens) | Java + Netty | PostgreSQL wire proxy and N+1 detector | Wire-level telemetry, no NL-to-SQL or RAG |
| [sqlloom](https://github.com/alexandrmotologa/sqlloom) | Go + React | PostgreSQL 3.0 storage engine | Storage engine, no hybrid vector routing |
| [ragdoctor](https://github.com/alexandrmotologa/ragdoctor) | Python | Static corpus contradiction and dead-chunk audit | Offline corpus QA, no live SQL AST guard |
| [temporag](https://github.com/alexandrmotologa/temporag) | Python + Next.js | Bi-temporal `tstzrange` + `pgvector` policy history | Time-travel policies, no SQL AST gate |
| [tenantrag](https://github.com/alexandrmotologa/tenantrag) | Python + Next.js | Multi-tenant RBAC + `tsvector` RRF gateway | Tenant RLS search, no Text-to-SQL planner |
| `sqlrag` | Python 3.12 + Next.js | Hybrid AST-verified SQL + entity-scoped `pgvector` | Unique dual-plane SQL/vector router |

## Workbench Walkthrough

| Dual-Plane Query Workbench | SQL AST Injection Guard |
| --- | --- |
| ![Workbench](docs/images/sqlrag_workbench.png?raw=true) | ![AST Block](docs/images/sqlrag_ast_block.png?raw=true) |

| Database Schema and File Loader | Query Audit Ledger and Outbox Gate |
| --- | --- |
| ![Schema](docs/images/sqlrag_schema.png?raw=true) | ![Audit History](docs/images/sqlrag_history.png?raw=true) |

## Architecture and Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): Request lifecycle, dual-plane split architecture, and Supabase vs SQLite WAL persistence modes.
- [docs/SQL_GUARDRAILS.md](docs/SQL_GUARDRAILS.md): `sqlglot` AST verification rules, wildcard/catalog blocking, and PostgreSQL/MySQL transpilation.
- [docs/supabase_schema.sql](docs/supabase_schema.sql): Isolated `sqlrag_*` DDL, `vector(384)` HNSW cosine index, Row-Level Security policies, and `SECURITY INVOKER` RPC functions (`exec_sqlrag_readonly`, `match_sqlrag_chunks`).

## Local Development

### Prerequisites

- Python 3.12+
- Node.js 20+ and npm

### 1. Python Backend (`uvicorn` in `.venv`)

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn sqlrag.server:app --reload --port 8000
```

### 2. Next.js Frontend

```bash
npm install
npm run dev
```

Open `http://localhost:3000`. Next.js proxies `/api/*` requests to `http://127.0.0.1:8000/api/*` locally, while `vercel.json` routes `/api/*` to `api/index.py` in production.

### 3. Tests and Static Checks

```bash
# Python tests and lint
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m ruff check .

# Frontend typecheck, lint, and build
npm run typecheck
npm run lint
npm run build
```

## Environment Variables

Copy `.env.example` to `.env` for local overrides. Without `SUPABASE_URL` or `GEMINI_API_KEY`, `sqlrag` runs against a local SQLite WAL store with deterministic 384-dimensional embeddings and deterministic NL-to-SQL routing.

## License

MIT. See [LICENSE](LICENSE).
