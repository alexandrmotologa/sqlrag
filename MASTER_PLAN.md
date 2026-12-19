# `sqlrag`: Architecture, Engineering and Vercel Deployment Master Plan

> Dual-plane hybrid query router fusing AST-verified read-only SQL (PostgreSQL & MySQL dialects) with `pgvector` unstructured document retrieval.
> Target positioning: Applied AI Engineer, RAG & Data Systems Architect, Full-Stack Python + Next.js Developer.
> Ecosystem synergy: Answers multi-part business questions spanning **structured SQL tables + unstructured `pgvector` documents** in one grounded response, maintaining 0% overlap with [queryproof](https://github.com/alexandrmotologa/queryproof) (Go pure Text-to-SQL falsifier), [pglite-studio](https://github.com/alexandrmotologa/pglite-studio) (in-browser WASM SQL IDE), and [n8n-enterprise-ai-pack](https://github.com/alexandrmotologa/n8n-enterprise-ai-pack).

## 1. Executive Summary and Strategic Positioning

### 1.1 Real-World Business Problem
SaaS startups aggregating customer operational data encounter an immediate split-truth failure when deploying standard RAG chatbots:
1. **Pure `pgvector` RAG fails on relational math:** Asking *"Which German enterprise accounts logged more than 2 P1 outages in Q4 and what SLA penalty applies in their contract?"* requires exact `COUNT` / `SUM` / `JOIN` queries across live database tables. Vector embeddings cannot aggregate metrics accurately and routinely hallucinate totals.
2. **Pure Text-to-SQL cannot read contracts or policies:** Generating SQL against relational order/ticket tables retrieves numeric metrics (`3 outages, EUR 48,000 ARR`), but misses unstructured contract clauses stored in PDFs and Markdown SLAs.
3. **Unsafe LLM-generated SQL:** Letting an LLM execute raw unparsed SQL risks destructive DDL/DML mutations (`DROP`, `DELETE`, `UPDATE`), stacked queries, `SELECT *` unbounded dumps, and dialect mismatches between **PostgreSQL** and **MySQL**.

### 1.2 Ecosystem Positioning (0% Overlap)
Positioned against related SQL, database, and RAG repositories with zero functional duplication:
- [queryproof](https://github.com/alexandrmotologa/queryproof): Go deterministic Text-to-SQL verification and falsification engine for data warehouses, with no `pgvector` document retrieval, no PostgreSQL/MySQL live dual-dialect routing, and no Python FastAPI synthesis pipeline.
- [querylens](https://github.com/alexandrmotologa/querylens): Java 21 Netty PostgreSQL wire-protocol proxy and N+1 anti-pattern detector.
- [sqlloom](https://github.com/alexandrmotologa/sqlloom): Go PostgreSQL 3.0 wire-protocol storage engine with React 19 UI.
- [dblens](https://github.com/alexandrmotologa/dblens): Universal terminal database studio and virtualized data grid across SQL/KV engines.
- [planforge](https://github.com/alexandrmotologa/planforge) / [indexlens](https://github.com/alexandrmotologa/indexlens) / [pg-lockguard](https://github.com/alexandrmotologa/pg-lockguard): Low-level SQL `EXPLAIN`, index, and lock diagnostics.
- [ragdoctor](https://github.com/alexandrmotologa/ragdoctor) / [ragfuzz](https://github.com/alexandrmotologa/ragfuzz): Offline knowledge-rot contradiction auditor (Python) and adversarial RAG fuzzer (Go).
- [temporag](https://github.com/alexandrmotologa/temporag): Bi-temporal `tstzrange` + `pgvector` time-travel retrieval engine for effective-dated policies.
- [tenantrag](https://github.com/alexandrmotologa/tenantrag): Multi-tenant RBAC and PostgreSQL Row-Level Security `pgvector` + `tsvector` RRF gateway.
- `sqlrag` (this project): A **Python 3.12 (`FastAPI`) + Next.js + PostgreSQL (`pgvector`)** **Dual-Plane Query Router**. It classifies natural-language questions into `STRUCTURED_SQL`, `UNSTRUCTURED_PGVECTOR`, or `HYBRID_SQL_PLUS_RAG`, validates and transpiles SQL ASTs across **PostgreSQL** and **MySQL** via `sqlglot` (`SELECT` + explicit `LIMIT <= 100` allowlist), executes parameterized relational queries, scopes `pgvector` cosine retrieval strictly to the returned entity IDs, and fuses SQL cells with verbatim contract quotes into one cited response.

### 1.3 Portfolio, GitHub and LinkedIn Positioning
- GitHub metadata coupling (14 topics across 4 dimensions):
  - Primary Domain: `rag`, `text-to-sql`, `pgvector`, `applied-ai`
  - Protocols / Formats: `postgresql`, `mysql`, `sql-ast`, `json-schema`
  - Engineering Patterns: `hybrid-retrieval`, `read-only-sql-guard`, `deterministic-fallback`
  - Stack / Category: `python`, `fastapi`, `nextjs`, `supabase`
- 90-second demo hook: Ask a composite question across structured B2B SaaS accounts/tickets and unstructured SLA contracts (`"Which German accounts breached >2 P1 incidents in Q4, what ARR is at risk, and what credit % does their contract mandate?"`), toggle **PostgreSQL vs. MySQL** dialect, inspect the **AST Read-Only SQL Gate** blocking an injected `; DROP TABLE` prompt while executing the safe `JOIN + GROUP BY` query, see **`pgvector` cosine retrieval** auto-filtered to those exact returned account IDs, and verify every number and contract clause side by side.

## 2. System Architecture

```
+-----------------------------------------------------------------------+
|             Next.js Dual-Plane Query Workbench (src/app/)             |
|   Natural-Language Console  +  Dialect Toggle (PostgreSQL | MySQL)    |
+-----------------------------------------------------------------------+
                                   |
                         REST JSON (/api/*)
                                   v
+-----------------------------------------------------------------------+
|          Python 3.12 FastAPI Engine (`api/index.py` / `sqlrag/`)      |
|                                                                       |
|  +-----------------------------+     +-----------------------------+  |
|  | Intent & Execution Planner  |---->| Deterministic SQL AST Guard |  |
|  | - Routes SQL / RAG / HYBRID |     | - `sqlglot` AST check       |  |
|  | - Gemini Server / BYOK +    |     | - Blocks DDL/DML/stacked    |  |
|  |   deterministic NL-to-SQL   |     | - Enforces LIMIT <= 100     |  |
|  +-----------------------------+     +-----------------------------+  |
|                     |                              |                  |
|                     v                              v                  |
|  +-----------------------------+     +-----------------------------+  |
|  | pgvector Contract Retriever |---->| Verified Answer Synthesizer |  |
|  | - Filtered by SQL result IDs|     | - Cites SQL cell coords +   |  |
|  | - Exact cosine similarity   |     |   verbatim contract quotes  |
|  +-----------------------------+     +-----------------------------+  |
+-------------------------------------|---------------------------------+
                                      |
                                      v
+-----------------------------------------------------------------------+
|   PostgreSQL + pgvector (`sqlrag_*` tables in Supabase Postgres)      |
|   Structured Tables (accounts, invoices, incidents) + `doc_chunks`    |
+-----------------------------------------------------------------------+
```

## 3. Mathematical, Algorithmic and Security Rules

### 3.1 Deterministic Intent Classification & SQL AST Guard (`sqlglot`)
- Routes every query through schema-aware classification (`STRUCTURED_SQL`, `UNSTRUCTURED_PGVECTOR`, `HYBRID_SQL_PLUS_RAG`) with deterministic fallback rules when no LLM key is present.
- **Zero-Bypass SQL Guardrail (`sqlglot` AST verification + lexical pre-check):**
  1. Rejects multiple statements (`;` stacked-query injection outside a single optional trailing semicolon) and parses with `sqlglot.parse(sql, read=dialect)` verifying `len(expressions) == 1`.
  2. Requires top-level AST node to be strictly `SELECT` (including `WITH ... SELECT` CTEs and `UNION`/`INTERSECT`/`EXCEPT` set operations where every branch is `SELECT`); rejects `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `TRUNCATE`, `COPY`, `GRANT`, `REVOKE`, `CALL`, `PRAGMA`, `INTO OUTFILE`, `INTO DUMPFILE`, and `FOR UPDATE` locking clauses.
  3. Blocks dangerous built-in functions (`pg_sleep`, `sleep`, `benchmark`, `load_file`, `pg_read_file`, `dblink`, `lo_import`, `query_to_xml`) and system catalog namespaces (`pg_catalog`, `pg_shadow`, `information_schema`, `mysql`, `sqlite_master`, `sqlrag_internal`).
  4. Validates every referenced base table against the workspace allowlist (`accounts`, `invoices`, `incidents`, `subscriptions`), returning `403` `SQL_TABLE_NOT_ALLOWED` if disallowed tables are probed, and validates referenced columns against each table's column allowlist (or declared CTE/alias columns).
  5. Automatically injects or caps `LIMIT <= 100` (`limit_clamped` flag when reduced) and enforces a `500 ms` statement timeout (`SET LOCAL statement_timeout = '500ms'` on PostgreSQL).
  6. Maps logical schema tables (`accounts`, `invoices`, `incidents`, `subscriptions`) to isolated physical tables (`sqlrag_*`) via `sqlglot` AST rewriting right before execution.
- Supports live **PostgreSQL** (`DATE_TRUNC`, `ILIKE`, `$1`, `pgvector <=>`) and **MySQL** (`DATE_FORMAT`, `LIKE`, `?`) transpilation preview via `sqlglot`, showing exact SQL syntax differences cleanly.

### 3.2 Two-Step Hybrid Entity-Scoped `pgvector` Retrieval
1. Execute verified structured query -> extract deduplicated matched entity keys `matchedAccountIds = [row.account_id ...]`.
2. Query `sqlrag_doc_chunks` in PostgreSQL using `1 - (embedding <=> $queryVec)` **constrained strictly via SQL `WHERE account_id = ANY($matchedAccountIds)`** (plus global policy chunks when `include_global=true`), preventing unrelated tenants or accounts from polluting top-k context.
3. **Zero-Row Hybrid Scope Guard:** When `HYBRID_SQL_PLUS_RAG` yields zero structured rows (`matchedAccountIds == []`), entity-scoped chunk retrieval returns zero account chunks rather than leaking unrelated accounts, reporting the empty SQL filter explicitly.
4. **Deterministic 384-Dim Embeddings + Gemini Optional Synthesis:** Generates normalized 384-dimensional vectors locally (token unigrams, bigrams, and character trigrams with signed feature hashing + L2 unit normalization) so cosine distance works identically in Supabase `pgvector` (`HNSW` index) and local SQLite without external API keys.
5. Enforce **Zero-Fabrication Answer Contract:** Numeric metrics must trace directly to returned SQL result rows (`[SQL: table.row]`); contractual claims must match exact verbatim substrings inside retrieved `pgvector` chunks.

### 3.3 Security & Cost Guardrails
- User question length capped at `600` characters; custom document/CSV schema uploads capped at `4 MB` / `20,000` chars.
- Supabase rate limiting (`sqlrag_rate_limits`): `8` AI query/SQL-synthesis requests per 2 minutes per hashed IP, `35/day` per IP, `150/day` global cap, seamlessly switching to the deterministic NL-to-SQL & BM25/`pgvector` router when exhausted.
- Anti-SSRF protection on optional Slack/Webhook audit export.

## 4. Core Workflows, Human Gates and UI Routes

1. `/` (**Dual-Plane Query Workbench**):
   - Natural-language ask bar with **SQL Injection Fault Test** preset (`"List accounts; DROP TABLE invoices--"`), **PostgreSQL / MySQL Dialect Toggle**, and live execution trace showing the **Planner Split (`SQL Branch` + `pgvector Branch`)**.
   - Side-by-side **SQL Result Grid + Executed Query Inspector** on the left and **Grounded Contract Chunks (`pgvector` Cosine Scores + Highlighted Quotes)** on the right, capped by the synthesized executive answer.
   - **Human Gate:** For destructive/high-impact operational recommendations (e.g., triggering SLA credit memo), surfaces explicit **Finance/Ops Approval** before queuing Outbox webhook dispatch.
2. `/schema` (**Database Schema, MySQL/Postgres Dialect Explorer & Data Loader**):
   - Interactive visual schema browser (`accounts`, `invoices`, `incidents`, `doc_chunks`) showing foreign keys, `pgvector` `HNSW` index stats, and clean CSV/Markdown upload (`<= 4 MB`) to ingest custom structured rows or policy documents.
3. `/history` (**Query Audit Ledger, Safety Blocks & Exports**):
   - Chronological audit log of approved queries, blocked AST SQL mutations (`BLOCKED_DDL_MUTATION`), latency splits (`SQL ms` vs `Vector ms`), and RFC-4180 CSV + A4 Printable Audit Brief export.

## 5. UX, Visual Design Identity, Accessibility and Persistence

### 5.1 Differentiated Visual Identity (Anti-Template Rule)
- **Design Genre & Palette:** *Dual-Plane Split Telemetry Workbench* on deep Cool Slate (`#F8FAFC`) paired with an **embedded Dark SQL/AST Terminal (`#0B1120`)** for live PostgreSQL/MySQL query inspection, Postgres Royal Blue (`#2563EB`), Vector Teal (`#0D9488`), and Guardrail Crimson (`#DC2626`).
- **Typography Pairing:** `IBM Plex Sans` structured UI labels paired with `IBM Plex Mono` (`tabular-nums`) for SQL queries, execution latency, ARR totals, and cosine scores.
- **Distinct Home (`/`) Architecture:** Avoids a generic 4-card KPI dashboard + table. Opens directly into a **Prompt Command Bar + Dual-Plane Split Execution Canvas** (`SQL Execution Pane` left vs. `pgvector Retrieval Pane` right) that illuminates which branch(es) fired in real time.

### 5.2 Hybrid Vercel Deployment Architecture & Persistence
- **Local & Vercel Architecture:** Root Next.js (`src/app/`) frontend paired with **Python 3.12 FastAPI** serverless entrypoint (`api/index.py` + `vercel.json` routing `/api/(.*)` -> `/api/index.py`; local `next.config.ts` dev rewrite forwarding `/api/*` to local `uvicorn sqlrag.server:app --port 8000`).
- **Supabase Persistence:** Isolated `sqlrag_*` tables in Supabase Postgres using real `vector(384)` / `pgvector` column + `HNSW` cosine index (`sqlrag_doc_chunks`), structured demo tables (`sqlrag_accounts`, `sqlrag_invoices`, `sqlrag_incidents`), and RLS policies.
- **Responsive & WCAG 2.1 AA:** Verified on live Vercel across `320px` to `1920px` (`0` overflow, `white-space: nowrap; flex-shrink: 0` on controls) + `accesslumens` (`0` Critical/Serious).

## 6. Directory Structure

```text
sqlrag/
├── api/
│   └── index.py                             # Vercel Python FastAPI ASGI entrypoint
├── sqlrag/
│   ├── __init__.py
│   ├── server.py                            # FastAPI routes (/api/health, /api/query, /api/ingest, /api/audit)
│   ├── planner.py                           # Dual-plane SQL vs pgvector vs Hybrid router
│   ├── sql_guard.py                         # sqlglot AST validator, dialect transpiler (PG/MySQL), LIMIT cap
│   ├── retriever.py                         # pgvector cosine SQL retrieval + deterministic local embedding fallback
│   ├── synthesizer.py                       # Grounded answer merger (SQL cells + verbatim quotes)
│   ├── ai_client.py                         # Gemini Server / BYOK + deterministic NL-to-SQL fallback
│   ├── storage.py                           # Supabase Postgres + pgvector adapter (`sqlrag_*`) + SQLite dev fallback
│   └── seed.py                              # Realistic B2B SaaS German/EU accounts, invoices, P1 incidents & SLA contracts
├── src/                                     # Next.js TypeScript frontend
│   ├── app/                                 # /, /schema, /history
│   └── components/                          # SplitExecutor, AstTerminal, DialectToggle, ActionLoader
├── docs/
│   ├── ARCHITECTURE.md
│   ├── SQL_GUARDRAILS.md
│   ├── supabase_schema.sql                  # Includes CREATE EXTENSION vector + HNSW index + RLS
│   └── images/
├── tests/                                   # pytest (SQL AST block, PG/MySQL transpilation, hybrid fusion, API)
├── pyproject.toml
├── requirements.txt
├── package.json
├── next.config.ts
├── vercel.json
├── .env.example
├── LICENSE
├── README.md
└── MASTER_PLAN.md
```

## 7. Implementation and Verification Roadmap

1. **Phase 1: Python FastAPI Engine, `sqlglot` AST Guard & `pgvector` Retriever (`sqlrag/`, `tests/`)**
   - Implement strict AST read-only validation (blocking DDL/DML/stacked queries), PostgreSQL/MySQL dialect planner, deterministic local embeddings + Supabase `pgvector` queries, and full `pytest` coverage (`python -m venv .venv`).
2. **Phase 2: Supabase `pgvector` Schema, Seed Data & API Routes**
   - Provision isolated `sqlrag_*` tables + HNSW `pgvector` index in Supabase Postgres, wire rate limits and anti-SSRF webhook outbox, and verify `/api/health`, `/api/query`, `/api/ingest`.
3. **Phase 3: Next.js Dual-Plane Workbench (`src/`)**
   - Build responsive Dual-Plane Split Executor, PostgreSQL/MySQL SQL inspector, schema ER explorer, custom upload modal, and CSV/A4 audit exports.
4. **Phase 4: Live Vercel Audit, Branding, Media & Release**
   - Verify `pytest`, `tsc --noEmit`, `eslint .`, `next build`, deploy live on Vercel, run Playwright 6-viewport responsive check + `accesslumens`, create logo/screenshots/demo GIF (`docs/images/sqlrag_demo.gif`), and update README.
