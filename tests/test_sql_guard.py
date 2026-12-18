"""Unit tests for deterministic sqlglot AST guardrails and PG/MySQL transpilation."""

from __future__ import annotations

from sqlrag.sql_guard import validate_and_transpile_sql


def test_blocks_multi_statement_drop_injection() -> None:
    res = validate_and_transpile_sql("SELECT account_id, name FROM accounts; DROP TABLE invoices--")
    assert not res.allowed
    assert res.decision == "BLOCKED_MULTI_STATEMENT"


def test_blocks_direct_ddl_and_dml_mutations() -> None:
    for sql in (
        "DROP TABLE invoices",
        "DELETE FROM accounts WHERE account_id = 'ACC-101'",
        "UPDATE accounts SET arr_eur = 0",
        "INSERT INTO invoices VALUES ('x','ACC-101','Q4',1,'Paid','2026-10-01')",
        "ALTER TABLE accounts ADD COLUMN hacked text",
        "TRUNCATE TABLE incidents",
    ):
        res = validate_and_transpile_sql(sql)
        assert not res.allowed
        assert res.decision == "BLOCKED_DDL_MUTATION"


def test_blocks_system_catalogs_and_disallowed_tables() -> None:
    for sql in (
        "SELECT usename FROM pg_shadow",
        "SELECT table_name FROM information_schema.tables",
        "SELECT * FROM sqlrag_internal.app_config",
        "SELECT * FROM users_secret",
    ):
        res = validate_and_transpile_sql(sql)
        assert not res.allowed
        assert res.decision == "SQL_TABLE_NOT_ALLOWED"


def test_blocks_unknown_columns_and_dangerous_functions() -> None:
    bad_col = validate_and_transpile_sql("SELECT a.account_id, a.password_hash FROM accounts a")
    assert not bad_col.allowed
    assert bad_col.decision == "SQL_COLUMN_NOT_ALLOWED"

    bad_fn = validate_and_transpile_sql("SELECT pg_sleep(5), account_id FROM accounts")
    assert not bad_fn.allowed
    assert bad_fn.decision == "BLOCKED_FORBIDDEN_FUNCTION"


def test_injects_and_clamps_limit_and_transpiles_dialects() -> None:
    no_limit = validate_and_transpile_sql("SELECT account_id, name FROM accounts WHERE name ILIKE '%rhein%'")
    assert no_limit.allowed
    assert no_limit.limit_applied == 100
    assert not no_limit.limit_clamped
    assert no_limit.postgres_sql is not None and "ILIKE" in no_limit.postgres_sql
    assert no_limit.mysql_sql is not None and "LIKE" in no_limit.mysql_sql

    over_limit = validate_and_transpile_sql("SELECT account_id, name FROM accounts LIMIT 5000")
    assert over_limit.allowed
    assert over_limit.limit_applied == 100
    assert over_limit.limit_clamped


def test_blocks_wildcards_and_unprojected_cte_columns() -> None:
    star = validate_and_transpile_sql("SELECT * FROM accounts")
    assert not star.allowed
    assert star.decision == "SQL_WILDCARD_NOT_ALLOWED"

    tbl_star = validate_and_transpile_sql("SELECT a.* FROM accounts a")
    assert not tbl_star.allowed
    assert tbl_star.decision == "SQL_WILDCARD_NOT_ALLOWED"

    count_star = validate_and_transpile_sql("SELECT a.country, COUNT(*) AS cnt FROM accounts a GROUP BY a.country")
    assert count_star.allowed

    bad_cte_col = validate_and_transpile_sql(
        "WITH p1 AS (SELECT account_id FROM incidents) "
        "SELECT a.account_id, p1.nonexistent FROM accounts a JOIN p1 ON p1.account_id = a.account_id"
    )
    assert not bad_cte_col.allowed
    assert bad_cte_col.decision == "SQL_COLUMN_NOT_ALLOWED"


def test_allows_cte_with_select_and_blocks_shadowing() -> None:
    good_cte = validate_and_transpile_sql(
        "WITH p1_counts AS (SELECT account_id, COUNT(incident_id) AS cnt FROM incidents WHERE severity = 'P1' GROUP BY account_id) "
        "SELECT a.account_id, a.name, p.cnt FROM accounts a JOIN p1_counts p ON p.account_id = a.account_id LIMIT 10"
    )
    assert good_cte.allowed

    shadow_cte = validate_and_transpile_sql(
        "WITH accounts AS (SELECT account_id FROM incidents) SELECT account_id FROM accounts"
    )
    assert not shadow_cte.allowed
    assert shadow_cte.decision == "SQL_TABLE_NOT_ALLOWED"
