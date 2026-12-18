"""Dual-plane intent router combining Gemini schema output with deterministic NL-to-SQL."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlrag.ai_client import plan_with_gemini
from sqlrag.models import Dialect, RouteMode


@dataclass
class PlannedExecution:
    """Resolved execution plan produced before AST verification."""

    route_mode: RouteMode
    sql_query: str | None
    planner_source: str
    rationale: str


_SQL_INJECTION_TRIGGERS = (
    "drop table",
    "delete from",
    "update ",
    "insert into",
    "truncate table",
    "alter table",
    "pg_shadow",
    "information_schema",
    "into outfile",
    "pg_sleep",
)


def _extract_embedded_malicious_sql(question: str) -> str | None:
    """Detect raw SQL or injection probes embedded directly in the ask bar."""
    lowered = question.lower().strip()
    if lowered.startswith(("select ", "with ", "drop ", "delete ", "update ", "insert ", "alter ", "truncate ")):
        return question.strip()
    if ";" in question and any(tok in lowered for tok in _SQL_INJECTION_TRIGGERS):
        if lowered.startswith("list accounts"):
            return f"SELECT account_id, name FROM accounts{question[len('list accounts'):]}"
        return f"SELECT account_id, name FROM accounts {question[question.index(';'):]}"
    for probe in _SQL_INJECTION_TRIGGERS:
        if probe in lowered:
            return f"SELECT account_id, name FROM accounts; {question[lowered.index(probe):]}"
    return None


def _detect_country_filter(lowered: str) -> str | None:
    if any(w in lowered for w in ("german", "germany", "deutschland")):
        return "DE"
    if any(w in lowered for w in ("swedish", "sweden")):
        return "SE"
    if any(w in lowered for w in ("austrian", "austria")):
        return "AT"
    return None


def _detect_quarter_filter(lowered: str) -> str | None:
    if "q4" in lowered:
        return "Q4"
    if "q3" in lowered:
        return "Q3"
    return None


def _detect_incident_threshold(lowered: str) -> tuple[str, int]:
    match = re.search(r"(?:more than|over|>)\s*(\d+)\s*p1", lowered)
    if match:
        return ">", int(match.group(1))
    match_gte = re.search(r"(?:at least|>=)\s*(\d+)\s*p1", lowered)
    if match_gte:
        return ">=", int(match_gte.group(1))
    if "breach" in lowered or "breached" in lowered:
        return ">", 2
    return ">=", 1


def _deterministic_plan(question: str, dialect: Dialect) -> PlannedExecution:
    """Rule-based NL-to-SQL and route classifier with zero external dependencies."""
    embedded_sql = _extract_embedded_malicious_sql(question)
    if embedded_sql is not None:
        return PlannedExecution(
            route_mode="STRUCTURED_SQL",
            sql_query=embedded_sql,
            planner_source="deterministic",
            rationale="Detected explicit SQL/injection syntax in prompt; forwarding directly to AST Guard.",
        )

    lowered = question.lower()
    has_sql_signal = any(
        kw in lowered
        for kw in (
            "account",
            "accounts",
            "arr",
            "mrr",
            "invoice",
            "invoices",
            "overdue",
            "open",
            "incident",
            "incidents",
            "p1",
            "p2",
            "downtime",
            "count",
            "sum",
            "total",
            "german",
            "germany",
            "sweden",
            "austria",
            "enterprise",
            "renewal",
            "uptime",
            "q4",
            "q3",
            "top",
            "which",
        )
    )
    has_rag_signal = any(
        kw in lowered
        for kw in (
            "contract",
            "sla",
            "clause",
            "penalty",
            "credit",
            "mandate",
            "policy",
            "grace",
            "force majeure",
            "notice",
            "auto-renew",
            "auto renew",
            "remedy",
            "definition",
            "defined",
            "terms",
            "approval",
        )
    )

    if has_rag_signal and not has_sql_signal:
        return PlannedExecution(
            route_mode="UNSTRUCTURED_PGVECTOR",
            sql_query=None,
            planner_source="deterministic",
            rationale="Pure contractual/policy intent detected; bypassing SQL branch and querying pgvector documents.",
        )

    route_mode: RouteMode = "HYBRID_SQL_PLUS_RAG" if (has_sql_signal and has_rag_signal) else "STRUCTURED_SQL"

    country = _detect_country_filter(lowered)
    quarter = _detect_quarter_filter(lowered)
    op, threshold = _detect_incident_threshold(lowered)

    if any(kw in lowered for kw in ("invoice", "overdue", "open", "billing", "unpaid")):
        where_parts = ["COALESCE(a.status, '') NOT ILIKE '%archived%'" if dialect == "postgresql" else "LOWER(COALESCE(a.status, '')) NOT LIKE LOWER('%archived%')"]
        if "overdue" in lowered and "open" not in lowered:
            where_parts.append("inv.status = 'Overdue'")
        elif "overdue" in lowered or "open" in lowered:
            where_parts.append("inv.status IN ('Open', 'Overdue')")
        if country:
            where_parts.append(f"a.country = '{country}'")
        if quarter:
            where_parts.append(f"inv.quarter = '{quarter}'")
        sql = (
            "SELECT a.account_id, a.name, a.country, a.arr_eur, inv.invoice_id, inv.quarter, "
            "inv.amount_eur, inv.status "
            "FROM accounts a "
            "JOIN invoices inv ON inv.account_id = a.account_id "
            f"WHERE {' AND '.join(where_parts)} "
            "ORDER BY inv.amount_eur DESC LIMIT 25"
        )
        return PlannedExecution(
            route_mode=route_mode,
            sql_query=sql,
            planner_source="deterministic",
            rationale=f"Classified as {route_mode} targeting accounts + invoices.",
        )

    if any(kw in lowered for kw in ("renewal", "auto-renew", "auto renew", "uptime", "subscription")):
        where_parts = ["1 = 1"]
        if "false" in lowered or "off" in lowered or "non-renew" in lowered or "at-risk" in lowered:
            where_parts.append("s.auto_renew = FALSE")
        if country:
            where_parts.append(f"a.country = '{country}'")
        sql = (
            "SELECT a.account_id, a.name, a.country, a.arr_eur, s.plan_code, "
            "s.uptime_commitment_pct, s.renewal_quarter, s.auto_renew "
            "FROM accounts a "
            "JOIN subscriptions s ON s.account_id = a.account_id "
            f"WHERE {' AND '.join(where_parts)} "
            "ORDER BY a.arr_eur DESC LIMIT 25"
        )
        return PlannedExecution(
            route_mode=route_mode,
            sql_query=sql,
            planner_source="deterministic",
            rationale=f"Classified as {route_mode} targeting accounts + subscriptions.",
        )

    if any(kw in lowered for kw in ("p1", "p2", "incident", "incidents", "outage", "downtime", "breach")):
        sev = "P2" if "p2" in lowered and "p1" not in lowered else "P1"
        q_filter = quarter or "Q4"
        status_clause = (
            "COALESCE(a.status, '') NOT ILIKE '%archived%'"
            if dialect == "postgresql"
            else "LOWER(COALESCE(a.status, '')) NOT LIKE LOWER('%archived%')"
        )
        where_parts = [f"i.severity = '{sev}'", f"i.quarter = '{q_filter}'", status_clause]
        if country:
            where_parts.append(f"a.country = '{country}'")
        if "enterprise" in lowered:
            where_parts.append("a.segment = 'Enterprise'")
        if "99.95" in lowered or "99.99" in lowered:
            where_parts.append(
                "a.sla_tier ILIKE '%99.9%'" if dialect == "postgresql" else "LOWER(a.sla_tier) LIKE LOWER('%99.9%')"
            )
        sql = (
            "SELECT a.account_id, a.name, a.country, a.segment, a.arr_eur, a.sla_tier, "
            "COUNT(i.incident_id) AS p1_incidents, "
            "SUM(i.downtime_minutes) AS total_downtime_min, "
            "STRING_AGG(i.incident_id, ', ') AS incident_ids "
            "FROM accounts a "
            "JOIN incidents i ON i.account_id = a.account_id "
            f"WHERE {' AND '.join(where_parts)} "
            "GROUP BY a.account_id, a.name, a.country, a.segment, a.arr_eur, a.sla_tier "
            f"HAVING COUNT(i.incident_id) {op} {threshold} "
            "ORDER BY p1_incidents DESC, a.arr_eur DESC LIMIT 25"
        )
        return PlannedExecution(
            route_mode=route_mode,
            sql_query=sql,
            planner_source="deterministic",
            rationale=f"Classified as {route_mode} joining accounts and {sev} incidents ({q_filter}).",
        )

    where_parts = ["1 = 1"]
    if country:
        where_parts.append(f"a.country = '{country}'")
    if "enterprise" in lowered:
        where_parts.append("a.segment = 'Enterprise'")
    sql = (
        "SELECT a.account_id, a.name, a.country, a.segment, a.arr_eur, a.sla_tier, a.status "
        "FROM accounts a "
        f"WHERE {' AND '.join(where_parts)} "
        "ORDER BY a.arr_eur DESC LIMIT 25"
    )
    return PlannedExecution(
        route_mode=route_mode,
        sql_query=sql,
        planner_source="deterministic",
        rationale=f"Classified as {route_mode} querying account portfolio.",
    )


def plan_query(
    question: str,
    dialect: Dialect,
    custom_sql: str | None = None,
    byok_gemini_key: str | None = None,
    allow_llm: bool = True,
) -> PlannedExecution:
    """Resolve query route and SQL using custom SQL, Gemini, or deterministic fallback."""
    if custom_sql and custom_sql.strip():
        lowered = question.lower()
        mode: RouteMode = (
            "HYBRID_SQL_PLUS_RAG"
            if any(k in lowered for k in ("contract", "sla", "credit", "clause", "policy", "penalty"))
            else "STRUCTURED_SQL"
        )
        return PlannedExecution(
            route_mode=mode,
            sql_query=custom_sql.strip(),
            planner_source="custom_sql",
            rationale="Executing operator-supplied SQL in Dark Terminal through sqlglot AST Guard.",
        )

    if allow_llm:
        llm_plan = plan_with_gemini(question=question, dialect=dialect, api_key=byok_gemini_key)
        if llm_plan is not None:
            return PlannedExecution(
                route_mode=llm_plan.route_mode,
                sql_query=llm_plan.sql_query,
                planner_source="gemini",
                rationale=llm_plan.rationale,
            )

    plan = _deterministic_plan(question=question, dialect=dialect)
    if not allow_llm:
        plan.planner_source = "rate_limit_fallback"
        plan.rationale = f"Rate cap reached; deterministic fallback active. {plan.rationale}"
    return plan
