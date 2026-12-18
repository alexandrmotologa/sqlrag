<h1 align="center">sqlrag</h1>

<p align="center">
  <strong>Dual-Plane Hybrid Query Router: AST-Verified Read-Only SQL (PostgreSQL & MySQL) + Entity-Scoped pgvector RAG</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Next.js-15-000000?style=flat-square&logo=next.js&logoColor=white" alt="Next.js 15" />
  <img src="https://img.shields.io/badge/pgvector-HNSW-336791?style=flat-square&logo=postgresql&logoColor=white" alt="pgvector HNSW" />
  <img src="https://img.shields.io/badge/License-MIT-2563EB?style=flat-square" alt="MIT License" />
</p>

`sqlrag` routes natural-language business questions across structured relational tables and unstructured contract documents in one execution trace. It validates every generated SQL statement through `sqlglot` AST rules across PostgreSQL and MySQL dialects, executes the safe `SELECT` query, scopes `pgvector` cosine retrieval to the exact returned entity IDs, and cites both SQL table rows and verbatim contract clauses side by side.

## Problem and Design

Standard RAG pipelines struggle when a question requires both relational math and unstructured policy text, such as:

> "Which German accounts logged more than 2 P1 incidents in Q4, what ARR is at risk, and what SLA credit percentage does their contract mandate?"

- Vector search alone guesses or drops aggregations like `COUNT`, `SUM`, and `GROUP BY`.
- Text-to-SQL alone retrieves numeric metrics (`3 incidents`, `EUR 148,000 ARR`) without reading SLA clauses stored in contract documents.
- Unchecked LLM-generated SQL exposes databases to `DROP`/`UPDATE`/`DELETE` mutations, stacked queries, unbounded `SELECT *` scans, and dialect mismatches between PostgreSQL and MySQL.

`sqlrag` solves all three in a split execution pipeline:

1. **Intent Planner**: Routes each prompt into `STRUCTURED_SQL`, `UNSTRUCTURED_PGVECTOR`, or `HYBRID_SQL_PLUS_RAG` using Gemini when configured or deterministic schema rules when offline.
2. **Deterministic `sqlglot` AST Guard**: Rejects multi-statement injections, blocks DDL/DML and system catalogs (`pg_catalog`, `information_schema`), verifies table and column allowlists (`accounts`, `subscriptions`, `invoices`, `incidents`), injects or caps `LIMIT <= 100`, and produces live PostgreSQL (`DATE_TRUNC`, `ILIKE`) and MySQL (`DATE_FORMAT`, `LIKE`) transpilation previews.
3. **Entity-Scoped `pgvector` Retrieval**: Extracts matched `account_id` keys from the SQL result set and runs cosine similarity (`<=>` on a 384-dimensional HNSW index) restricted via `WHERE account_id = ANY(matched_ids)`. If the SQL branch returns zero rows in hybrid mode, account chunks are skipped instead of bleeding unrelated tenants into context.
4. **Grounded Synthesizer and Human Gate**: Binds every numeric metric to `[SQL: table.row]` and every contractual claim to a verbatim substring from retrieved chunks. Credit memo proposals enter an explicit Finance/Ops approval queue (`sqlrag_outbox`) before optional HMAC-signed webhook dispatch.

## Ecosystem Positioning (Zero Overlap)

Within the `B:\workgit` repository suite, `sqlrag` sits cleanly alongside specialized tools without duplicating functionality:

| Project | Stack | Focus | Overlap with `sqlrag` |
| --- | --- | --- | --- |
| `queryproof` | Go + React | Text-to-SQL warehouse falsification | No `pgvector`, no dual-dialect PG/MySQL RAG fusion |
| `querylens` | Java + Netty | PostgreSQL wire proxy & N+1 detector | Wire-level telemetry, no NL-to-SQL or RAG |
| `sqlloom` | Go + React | PostgreSQL 3.0 storage engine | Storage engine, no hybrid vector routing |
| `ragdoctor` | Python | Static corpus contradiction & dead-chunk audit | Offline corpus QA, no live SQL AST guard |
| `temporag` | Python + Next.js | Bi-temporal `tstzrange` + `pgvector` policy history | Time-travel policies, no SQL AST gate |
| `tenantrag` | Python + Next.js | Multi-tenant RBAC + `tsvector` RRF gateway | Tenant RLS search, no Text-to-SQL planner |
| `sqlrag` | Python 3.12 + Next.js | Hybrid AST-verified SQL + entity-scoped `pgvector` | Unique dual-plane SQL/vector router |

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/SQL_GUARDRAILS.md](docs/SQL_GUARDRAILS.md) for pipeline diagrams, AST validation rules, and [docs/supabase_schema.sql](docs/supabase_schema.sql) for the PostgreSQL `pgvector` DDL, HNSW index, and RLS policies.

## Workbench Views

- **`/` (Dual-Plane Query Workbench)**: Prompt bar with SQL injection fault test presets, PostgreSQL/MySQL dialect toggle, live Dark AST Terminal, side-by-side SQL result table and `pgvector` contract quotes, synthesized answer, and Finance/Ops SLA credit approval queue.
- **`/schema` (Schema Explorer and Loader)**: Inspects `accounts`, `subscriptions`, `invoices`, `incidents`, and `doc_chunks`, shows `HNSW` index status, and ingests custom CSV rows or Markdown contracts up to 4 MB.
- **`/history` (Query Audit Ledger)**: Displays chronological query audits, blocked SQL mutation attempts (`BLOCKED_DDL_MUTATION`), SQL vs vector latency splits, and RFC-4180 CSV or printable A4 audit brief exports.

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

Open `http://localhost:3000`. Next.js proxies `/api/*` requests to `http://127.0.0.1:8000/api/*` automatically in development, while `vercel.json` routes `/api/*` to `api/index.py` in production.

### 3. Tests and Static Checks

```bash
# Python tests and lint
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .

# Frontend typecheck, lint, and build
npm run typecheck
npm run lint
npm run build
```

## Environment Variables

Copy `.env.example` to `.env` for local overrides. Without `SUPABASE_URL` or `GEMINI_API_KEY`, `sqlrag` runs cleanly against a local SQLite WAL store with deterministic 384-dimensional embeddings and deterministic NL-to-SQL routing.

## License

MIT. See [LICENSE](LICENSE).
