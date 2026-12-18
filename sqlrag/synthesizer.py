"""Zero-fabrication synthesizer binding SQL table cells to verbatim contract quotes."""

from __future__ import annotations

import re
from typing import Any

from sqlrag.models import CitationBinding, RouteMode, SqlExecutionResult, VectorChunkHit


def _evaluate_credit_pct(text: str, p1_count: int | None) -> float | None:
    """Evaluate contractual credit percentage while respecting incident thresholds."""
    lowered = text.lower()
    if "p2 incidents do not accrue" in lowered and (p1_count is None or p1_count == 0):
        return None

    # Handle tiered escalator clauses like "Two P1 outages ... 5% ... more than two ... 20%"
    tiered = re.search(
        r"two\s+p1\s+outages.*?(\d+(?:\.\d+)?)\s*%.*?more\s+than\s+two\s+p1\s+outages.*?(\d+(?:\.\d+)?)\s*%",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if tiered:
        if p1_count is None or p1_count < 2:
            return None
        return float(tiered.group(2)) if p1_count > 2 else float(tiered.group(1))

    # Threshold clauses requiring > 2 P1 incidents
    if re.search(r"(more\s+than\s+2|exceed\s+2|exceeding\s+2)", lowered) and (p1_count is None or p1_count <= 2):
        return None

    match = re.search(
        r"(\d+(?:\.\d+)?)\s*%\s*(?:quarterly\s+invoice\s+)?(?:service\s+|sla\s+|warning\s+)?credit",
        text,
        re.IGNORECASE,
    )
    if match:
        return float(match.group(1))
    return None


def _extract_cap_eur(text: str) -> float | None:
    match = re.search(r"capped\s+at\s+EUR\s+([\d,]+(?:\.\d+)?)", text, re.IGNORECASE)
    if match:
        return float(match.group(1).replace(",", ""))
    return None


def _format_row_metrics(row: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in ("country", "segment", "p1_incidents", "total_downtime_min", "arr_eur", "amount_eur", "status", "renewal_quarter"):
        if key in row and row[key] is not None:
            val = row[key]
            if key in ("arr_eur", "amount_eur") and isinstance(val, (int, float)):
                parts.append(f"{key}=EUR {val:,.2f}")
            else:
                parts.append(f"{key}={val}")
    return ", ".join(parts) if parts else "matched SQL record"


def synthesize_grounded_answer(
    question: str,
    route_mode: RouteMode,
    sql_result: SqlExecutionResult,
    vector_hits: list[VectorChunkHit],
) -> tuple[str, list[CitationBinding], list[dict[str, Any]]]:
    """Synthesize a cited answer and Finance/Ops SLA credit memo proposals."""
    if route_mode == "UNSTRUCTURED_PGVECTOR":
        if not vector_hits:
            return (
                "No matching policy or contract clauses were retrieved from `pgvector` for this query.",
                [],
                [],
            )
        lines = ["**Retrieved Policy & Contract Clauses (`pgvector` cosine search):**"]
        for hit in vector_hits[:4]:
            lines.append(
                f"- **{hit.doc_title}** ({hit.section_ref}, similarity `{hit.similarity:.3f}`): "
                f'"{hit.content}"'
            )
        return "\n".join(lines), [], []

    if not sql_result.executed:
        return (
            f"Execution halted by SQL AST Guard before touching the database: {sql_result.error or 'blocked query.'}",
            [],
            [],
        )

    if sql_result.row_count == 0:
        note = (
            "SQL query returned 0 matching rows. Entity-scoped `pgvector` retrieval was skipped "
            "to prevent unrelated contract clauses from entering context."
        )
        if vector_hits:
            note += "\n\n**Global Policy Baseline:**\n" + "\n".join(
                f'- {h.doc_title} ({h.section_ref}): "{h.content}"' for h in vector_hits[:2]
            )
        return note, [], []

    chunks_by_acct: dict[str, list[VectorChunkHit]] = {}
    for hit in vector_hits:
        if hit.account_id:
            chunks_by_acct.setdefault(hit.account_id, []).append(hit)

    citations: list[CitationBinding] = []
    proposals: list[dict[str, Any]] = []
    lines: list[str] = []

    if route_mode == "STRUCTURED_SQL":
        lines.append(f"**Structured SQL Result ({sql_result.row_count} row(s) in {sql_result.sql_ms:.1f} ms):**")
        for idx, row in enumerate(sql_result.rows[:10], start=1):
            acct_id = str(row.get("account_id") or f"ROW-{idx}")
            acct_name = str(row.get("name") or acct_id)
            metric_summary = _format_row_metrics(row)
            lines.append(f"- **{acct_name}** (`[SQL: row {idx}]`): {metric_summary}")
            citations.append(
                CitationBinding(
                    account_id=acct_id,
                    account_name=acct_name,
                    sql_ref=f"SQL:row_{idx}",
                    metric_summary=metric_summary,
                )
            )
        return "\n".join(lines), citations, proposals

    # HYBRID_SQL_PLUS_RAG fusion (deduplicate ARR across multiple invoices/rows per account)
    unique_arr_by_acct: dict[str, float] = {}
    for row in sql_result.rows:
        aid = str(row.get("account_id") or "")
        if aid and aid not in unique_arr_by_acct:
            unique_arr_by_acct[aid] = float(row.get("arr_eur") or 0.0)
    total_arr = sum(unique_arr_by_acct.values())
    lines.append(
        f"**Dual-Plane Synthesis ({sql_result.row_count} SQL row(s), EUR {total_arr:,.2f} ARR in scope):**"
    )

    for idx, row in enumerate(sql_result.rows[:10], start=1):
        acct_id = str(row.get("account_id") or f"ROW-{idx}")
        acct_name = str(row.get("name") or acct_id)
        metric_summary = _format_row_metrics(row)
        acct_chunks = chunks_by_acct.get(acct_id, [])
        top_chunk = acct_chunks[0] if acct_chunks else None

        p1_count = int(row["p1_incidents"]) if row.get("p1_incidents") is not None else None
        credit_pct = _evaluate_credit_pct(top_chunk.content, p1_count) if top_chunk else None
        quarterly_base = float(row.get("amount_eur") or (float(row.get("arr_eur") or 0.0) / 4.0))
        credit_eur: float | None = None
        if credit_pct is not None and quarterly_base > 0:
            raw_credit = round(quarterly_base * (credit_pct / 100.0), 2)
            cap = _extract_cap_eur(top_chunk.content) if top_chunk else None
            credit_eur = min(raw_credit, cap) if cap is not None else raw_credit

        if top_chunk:
            credit_note = (
                f" -> Estimated SLA credit: **{credit_pct:.0f}% (EUR {credit_eur:,.2f})**"
                if credit_pct is not None and credit_eur is not None
                else ""
            )
            lines.append(
                f"- **{acct_name}** (`[SQL: row {idx}]` {metric_summary}) | "
                f"**{top_chunk.doc_title}, {top_chunk.section_ref}** (`cos={top_chunk.similarity:.3f}`): "
                f'"{top_chunk.content}"{credit_note}'
            )
        else:
            lines.append(f"- **{acct_name}** (`[SQL: row {idx}]` {metric_summary}) | No entity contract chunk indexed.")

        citations.append(
            CitationBinding(
                account_id=acct_id,
                account_name=acct_name,
                sql_ref=f"SQL:row_{idx}",
                metric_summary=metric_summary,
                contract_ref=f"{top_chunk.doc_title} ({top_chunk.section_ref})" if top_chunk else None,
                verbatim_quote=top_chunk.content if top_chunk else None,
                suggested_credit_pct=credit_pct,
                suggested_credit_eur=credit_eur,
            )
        )

        if (
            top_chunk
            and credit_pct is not None
            and credit_eur is not None
            and p1_count is not None
            and p1_count >= 2
            and ("breach" in question.lower() or "credit" in question.lower() or "penalty" in question.lower() or p1_count > 2)
        ):
            proposals.append(
                {
                    "account_id": acct_id,
                    "account_name": acct_name,
                    "credit_pct": credit_pct,
                    "credit_amount_eur": credit_eur,
                    "sql_citation": f"SQL:row_{idx} ({metric_summary})",
                    "contract_quote": f"[{top_chunk.doc_title} / {top_chunk.section_ref}] {top_chunk.content}",
                }
            )

    return "\n".join(lines), citations, proposals
