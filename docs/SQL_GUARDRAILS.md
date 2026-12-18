# SQL AST Guardrails and Dialect Transpilation

Every SQL candidate (whether produced by Gemini, the deterministic NL-to-SQL planner, or edited in the Dual-Plane Workbench) passes through `sqlrag/sql_guard.py` before reaching any database engine.

## Verification Pipeline

1. **Input Size and Lexical Pre-Check**
   - Rejects empty queries and queries exceeding 4,000 characters.
   - Strips a single optional trailing semicolon and rejects any remaining semicolons outside string literals to stop stacked-query injection (`; DROP TABLE invoices`).
   - Rejects dangerous lexical patterns including `INTO OUTFILE`, `INTO DUMPFILE`, `COPY ... PROGRAM`, and locking clauses (`FOR UPDATE`, `LOCK IN SHARE MODE`).

2. **AST Parsing via `sqlglot`**
   - Parses with `sqlglot.parse(sql, read=dialect)` for `postgres` or `mysql` and requires exactly one root expression (`len(expressions) == 1`).
   - Verifies the root node is `exp.Select` or a set operation (`exp.Union`, `exp.Intersect`, `exp.Except`) whose branches are all `exp.Select`.
   - Rejects every mutation or command node anywhere in the tree: `Insert`, `Update`, `Delete`, `Drop`, `Alter`, `Create`, `Command`, `Merge`, `TruncateTable`, `Transaction`, `Commit`, `Rollback`, `Grant`, `Pragma`, `Use`, `Set`.

3. **Table, Schema, Wildcard, and Column Allowlist**
   - Walks all `exp.Table` nodes in the AST.
   - Blocks explicit schema prefixes (`pg_catalog`, `information_schema`, `mysql`, `sys`, `sqlrag_internal`) and returns `SQL_TABLE_NOT_ALLOWED` (HTTP 403) for any table outside `{accounts, invoices, incidents, subscriptions}` (except declared CTE names that do not shadow base tables).
   - Blocks `SELECT *` and `table.*` wildcards (`SQL_WILDCARD_NOT_ALLOWED`, allowing `COUNT(*)`) to prevent unbounded table dumps.
   - Blocks system catalog prefixes (`pg_`, `sqlite_`) and dangerous functions (`pg_sleep`, `sleep`, `benchmark`, `load_file`, `pg_read_file`, `pg_ls_dir`, `dblink`, `lo_import`, `lo_export`, `query_to_xml`, `inet_client_addr`).
   - Validates `exp.Column` names against the allowlisted columns of referenced base tables, projected CTE columns, or declared subquery aliases.

4. **Deterministic `LIMIT` Enforcement**
   - Inspects the outermost `LIMIT` expression.
   - If missing, injects `LIMIT 100`.
   - If greater than `100` (or non-integer), clamps it to `100` and marks `limit_clamped = true` in the telemetry response.

5. **Dual-Dialect Transpilation and Physical Isolation**
   - Emits normalized SQL for both **PostgreSQL** and **MySQL** via `sqlglot` (`exp.transpile` / `.sql(dialect=...)`) so operators can compare `DATE_TRUNC` vs `DATE_FORMAT` and `ILIKE` vs `LIKE`.
   - Rewrites logical table names into isolated workspace-scoped CTEs at execution time, preventing cross-workspace leakage.
