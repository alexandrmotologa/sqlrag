"""Deterministic SQL AST validator and PostgreSQL/MySQL transpiler built on sqlglot."""

from __future__ import annotations

import re

import sqlglot
from sqlglot import exp

from sqlrag.models import AstGuardResult, Dialect

ALLOWED_TABLES: dict[str, set[str]] = {
    "accounts": {
        "account_id",
        "name",
        "country",
        "segment",
        "arr_eur",
        "sla_tier",
        "status",
        "created_at",
    },
    "subscriptions": {
        "subscription_id",
        "account_id",
        "plan_code",
        "mrr_eur",
        "uptime_commitment_pct",
        "renewal_quarter",
        "auto_renew",
    },
    "invoices": {
        "invoice_id",
        "account_id",
        "quarter",
        "amount_eur",
        "status",
        "issued_at",
    },
    "incidents": {
        "incident_id",
        "account_id",
        "severity",
        "quarter",
        "downtime_minutes",
        "root_cause",
        "resolved",
        "occurred_at",
    },
}

ALL_ALLOWED_COLUMNS: set[str] = {col for cols in ALLOWED_TABLES.values() for col in cols}

FORBIDDEN_EXPRESSION_TYPES: tuple[type[exp.Expression], ...] = tuple(
    t
    for t in (
        getattr(exp, "Insert", None),
        getattr(exp, "Update", None),
        getattr(exp, "Delete", None),
        getattr(exp, "Drop", None),
        getattr(exp, "Alter", None),
        getattr(exp, "Create", None),
        getattr(exp, "Command", None),
        getattr(exp, "Merge", None),
        getattr(exp, "TruncateTable", None),
        getattr(exp, "Transaction", None),
        getattr(exp, "Commit", None),
        getattr(exp, "Rollback", None),
        getattr(exp, "Grant", None),
        getattr(exp, "Pragma", None),
        getattr(exp, "Use", None),
        getattr(exp, "Set", None),
        getattr(exp, "Lock", None),
    )
    if t is not None
)

FORBIDDEN_SCHEMAS: set[str] = {
    "pg_catalog",
    "information_schema",
    "mysql",
    "sys",
    "performance_schema",
    "sqlrag_internal",
    "sqlite_temp_master",
    "sqlite_master",
}

FORBIDDEN_FUNCTIONS: set[str] = {
    "pg_sleep",
    "sleep",
    "benchmark",
    "load_file",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "dblink",
    "dblink_exec",
    "lo_import",
    "lo_export",
    "query_to_xml",
    "inet_client_addr",
    "current_setting",
    "set_config",
}

MAX_LIMIT = 100
_SQLGLOT_DIALECT: dict[Dialect, str] = {"postgresql": "postgres", "mysql": "mysql"}


def _strip_single_trailing_semicolon(sql: str) -> tuple[str, bool]:
    """Strip one trailing semicolon outside string literals; report extra semicolons."""
    stripped = sql.strip()
    if stripped.endswith(";"):
        stripped = stripped[:-1].rstrip()

    in_single = False
    in_double = False
    escaped = False
    for ch in stripped:
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ";" and not in_single and not in_double:
            return stripped, True
    return stripped, False


def _is_select_root(node: exp.Expression) -> bool:
    if isinstance(node, exp.Select):
        return True
    if isinstance(node, (exp.Union, exp.Intersect, exp.Except)):
        return _is_select_root(node.left) and _is_select_root(node.right)
    return False


def _collect_cte_aliases(
    tree: exp.Expression,
) -> tuple[dict[str, set[str]], set[str], bool]:
    """Collect CTE projected columns, declared aliases, and base-table shadowing."""
    cte_columns: dict[str, set[str]] = {}
    table_aliases: set[str] = set()
    select_aliases: set[str] = set()

    for cte in tree.find_all(exp.CTE):
        alias = cte.alias_or_name.lower()
        if alias:
            if alias in ALLOWED_TABLES:
                return cte_columns, select_aliases, True
            proj_cols: set[str] = set()
            if isinstance(cte.this, exp.Select):
                for proj in cte.this.expressions:
                    col_alias = (proj.alias_or_name or "").lower()
                    if col_alias:
                        proj_cols.add(col_alias)
            cte_columns[alias] = proj_cols

    for tbl in tree.find_all(exp.Table):
        if tbl.alias:
            table_aliases.add(tbl.alias.lower())

    for alias_node in tree.find_all(exp.Alias):
        if alias_node.alias:
            select_aliases.add(alias_node.alias.lower())

    return cte_columns, table_aliases | select_aliases, False


def _apply_limit_cap(tree: exp.Expression) -> tuple[int, bool]:
    """Ensure top-level SELECT has an explicit LIMIT <= 100."""
    limit_node = tree.args.get("limit")
    if limit_node is None:
        tree.set("limit", exp.Limit(expression=exp.Literal.number(MAX_LIMIT)))
        return MAX_LIMIT, False

    expr = limit_node.expression
    if isinstance(expr, exp.Literal) and expr.is_int:
        value = int(expr.this)
        if value <= 0 or value > MAX_LIMIT:
            limit_node.set("expression", exp.Literal.number(MAX_LIMIT))
            return MAX_LIMIT, True
        return value, False

    limit_node.set("expression", exp.Literal.number(MAX_LIMIT))
    return MAX_LIMIT, True


def _format_dialects(tree: exp.Expression) -> tuple[str, str, str]:
    logical = tree.sql(dialect="postgres", pretty=False)
    postgres_sql = tree.sql(dialect="postgres", pretty=True)
    mysql_sql = tree.sql(dialect="mysql", pretty=True)
    return logical, postgres_sql, mysql_sql


def validate_and_transpile_sql(raw_sql: str, dialect: Dialect = "postgresql") -> AstGuardResult:
    """Validate SQL strictly via sqlglot AST and emit PostgreSQL and MySQL previews."""
    candidate = (raw_sql or "").strip()
    if not candidate:
        return AstGuardResult(
            allowed=False,
            decision="SQL_SYNTAX_ERROR",
            reason="SQL query cannot be empty.",
        )

    if len(candidate) > 4000:
        return AstGuardResult(
            allowed=False,
            decision="SQL_SYNTAX_ERROR",
            reason="SQL query exceeds 4,000 character safety bound.",
        )

    cleaned, has_inner_semicolon = _strip_single_trailing_semicolon(candidate)
    if has_inner_semicolon:
        return AstGuardResult(
            allowed=False,
            decision="BLOCKED_MULTI_STATEMENT",
            reason="Blocked stacked multi-statement SQL injection containing ';'.",
        )

    if re.search(r"\binto\s+(outfile|dumpfile)\b|\bfor\s+update\b|\block\s+in\s+share\s+mode\b", cleaned, re.IGNORECASE):
        return AstGuardResult(
            allowed=False,
            decision="BLOCKED_DDL_MUTATION",
            reason="Blocked file export or row-locking SQL clause.",
        )

    read_dialect = _SQLGLOT_DIALECT[dialect]
    try:
        parsed_list = sqlglot.parse(cleaned, read=read_dialect)
    except sqlglot.errors.ParseError as exc:
        return AstGuardResult(
            allowed=False,
            decision="SQL_SYNTAX_ERROR",
            reason=f"SQL parse error ({dialect}): {str(exc)[:180]}",
        )

    if len(parsed_list) != 1 or parsed_list[0] is None:
        return AstGuardResult(
            allowed=False,
            decision="BLOCKED_MULTI_STATEMENT",
            reason="Exactly one SQL statement is permitted per request.",
        )

    tree = parsed_list[0]

    for node in tree.walk():
        if isinstance(node, FORBIDDEN_EXPRESSION_TYPES):
            return AstGuardResult(
                allowed=False,
                decision="BLOCKED_DDL_MUTATION",
                reason=f"Blocked forbidden SQL operation: {node.__class__.__name__.upper()}.",
                ast_node_type=node.__class__.__name__,
            )

    if not _is_select_root(tree):
        return AstGuardResult(
            allowed=False,
            decision="BLOCKED_DDL_MUTATION",
            reason=f"Only read-only SELECT queries are permitted (found {tree.__class__.__name__}).",
            ast_node_type=tree.__class__.__name__,
        )

    cte_columns, known_aliases, shadows_base = _collect_cte_aliases(tree)
    if shadows_base:
        return AstGuardResult(
            allowed=False,
            decision="SQL_TABLE_NOT_ALLOWED",
            reason="CTE aliases may not shadow core schema tables.",
        )

    for fn in tree.find_all(exp.Anonymous, exp.Func):
        raw_name = fn.this if isinstance(fn, exp.Anonymous) else (getattr(fn, "name", "") or fn.sql_name())
        fn_name = str(raw_name or "").lower()
        if fn_name in FORBIDDEN_FUNCTIONS:
            return AstGuardResult(
                allowed=False,
                decision="BLOCKED_FORBIDDEN_FUNCTION",
                reason=f"Blocked disallowed SQL function '{fn_name}'.",
                ast_node_type=fn.__class__.__name__,
            )

    referenced_tables: list[str] = []
    alias_to_table: dict[str, str] = {}
    alias_to_cte: dict[str, str] = {}
    subquery_aliases: set[str] = {
        sub.alias.lower() for sub in tree.find_all(exp.Subquery) if sub.alias
    }

    for tbl in tree.find_all(exp.Table):
        schema_name = (tbl.db or "").lower()
        table_name = (tbl.name or "").lower()
        if schema_name and schema_name in FORBIDDEN_SCHEMAS:
            return AstGuardResult(
                allowed=False,
                decision="SQL_TABLE_NOT_ALLOWED",
                reason=f"Blocked system schema reference '{schema_name}.{table_name}'.",
            )
        if schema_name:
            return AstGuardResult(
                allowed=False,
                decision="SQL_TABLE_NOT_ALLOWED",
                reason=f"Explicit schema prefix '{schema_name}' is not allowed.",
            )
        if table_name.startswith(("pg_", "sqlite_")):
            return AstGuardResult(
                allowed=False,
                decision="SQL_TABLE_NOT_ALLOWED",
                reason=f"Blocked system catalog table '{table_name}'.",
            )
        if table_name in cte_columns:
            cte_alias = (tbl.alias or table_name).lower()
            alias_to_cte[cte_alias] = table_name
            continue
        if table_name not in ALLOWED_TABLES:
            return AstGuardResult(
                allowed=False,
                decision="SQL_TABLE_NOT_ALLOWED",
                reason=f"Table '{table_name}' is outside the workspace allowlist ({', '.join(sorted(ALLOWED_TABLES))}).",
            )
        if table_name not in referenced_tables:
            referenced_tables.append(table_name)
        alias_key = (tbl.alias or table_name).lower()
        alias_to_table[alias_key] = table_name

    if not referenced_tables:
        return AstGuardResult(
            allowed=False,
            decision="SQL_TABLE_NOT_ALLOWED",
            reason="Query must reference at least one allowlisted domain table.",
        )

    for star in tree.find_all(exp.Star):
        if not isinstance(star.parent, exp.Count):
            return AstGuardResult(
                allowed=False,
                decision="SQL_WILDCARD_NOT_ALLOWED",
                reason="Wildcard SELECT * is blocked to prevent unbounded table dumps; specify explicit columns.",
                ast_node_type="Star",
            )

    allowed_cols_for_query: set[str] = set()
    for tbl_name in referenced_tables:
        allowed_cols_for_query |= ALLOWED_TABLES[tbl_name]
    for cte_cols in cte_columns.values():
        allowed_cols_for_query |= cte_cols
    allowed_cols_for_query |= known_aliases

    for col in tree.find_all(exp.Column):
        col_name = (col.name or "").lower()
        if not col_name:
            continue
        if col_name == "*":
            return AstGuardResult(
                allowed=False,
                decision="SQL_WILDCARD_NOT_ALLOWED",
                reason="Wildcard table.* is blocked; specify explicit columns.",
            )
        col_table = (col.table or "").lower()
        if col_table and col_table in alias_to_table:
            target_tbl = alias_to_table[col_table]
            if col_name not in ALLOWED_TABLES[target_tbl]:
                return AstGuardResult(
                    allowed=False,
                    decision="SQL_COLUMN_NOT_ALLOWED",
                    reason=f"Column '{col_table}.{col_name}' does not exist on table '{target_tbl}'.",
                )
        elif col_table and col_table in alias_to_cte:
            target_cte = alias_to_cte[col_table]
            if cte_columns[target_cte] and col_name not in cte_columns[target_cte]:
                return AstGuardResult(
                    allowed=False,
                    decision="SQL_COLUMN_NOT_ALLOWED",
                    reason=f"Column '{col_table}.{col_name}' is not projected by CTE '{target_cte}'.",
                )
        elif col_table and col_table in subquery_aliases:
            if col_name not in allowed_cols_for_query:
                return AstGuardResult(
                    allowed=False,
                    decision="SQL_COLUMN_NOT_ALLOWED",
                    reason=f"Column '{col_table}.{col_name}' is not in the allowlisted schema.",
                )
        elif col_table:
            return AstGuardResult(
                allowed=False,
                decision="SQL_COLUMN_NOT_ALLOWED",
                reason=f"Table alias '{col_table}' is not declared in this query.",
            )
        elif col_name not in allowed_cols_for_query:
            return AstGuardResult(
                allowed=False,
                decision="SQL_COLUMN_NOT_ALLOWED",
                reason=f"Column '{col_name}' is not in the allowlisted schema.",
            )

    limit_applied, limit_clamped = _apply_limit_cap(tree)
    logical_sql, postgres_sql, mysql_sql = _format_dialects(tree)

    return AstGuardResult(
        allowed=True,
        decision="ALLOWED",
        reason="AST verified: read-only SELECT with allowlisted tables, columns, and LIMIT <= 100.",
        logical_sql=logical_sql,
        postgres_sql=postgres_sql,
        mysql_sql=mysql_sql,
        referenced_tables=referenced_tables,
        limit_applied=limit_applied,
        limit_clamped=limit_clamped,
        ast_node_type=tree.__class__.__name__,
    )


def rewrite_logical_sql_for_sqlite(logical_sql: str) -> str:
    """Rewrite logical table names to SQLite sqlrag_* physical tables via sqlglot AST."""
    tree = sqlglot.parse_one(logical_sql, read="postgres")
    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE) if c.alias_or_name}

    for tbl in tree.find_all(exp.Table):
        name = (tbl.name or "").lower()
        if name in ALLOWED_TABLES and name not in cte_names:
            tbl.set("this", exp.to_identifier(f"sqlrag_{name}"))

    return tree.sql(dialect="sqlite")
