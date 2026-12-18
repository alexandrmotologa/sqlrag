"""FastAPI application for the sqlrag dual-plane query router."""

from __future__ import annotations

import csv
import io
import math
import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from sqlrag.ai_client import dispatch_webhook_with_hmac
from sqlrag.models import (
    AstGuardResult,
    IngestRequest,
    OutboxActionRequest,
    QueryRequest,
    QueryResponse,
    SqlExecutionResult,
)
from sqlrag.planner import plan_query
from sqlrag.retriever import chunk_markdown_document, embed_text
from sqlrag.sql_guard import validate_and_transpile_sql
from sqlrag.storage import SQLiteStore, SupabaseStore, create_store, hash_ip
from sqlrag.synthesizer import synthesize_grounded_answer

load_dotenv()

app = FastAPI(title="sqlrag API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_STORE: SQLiteStore | SupabaseStore | None = None


def get_store() -> SQLiteStore | SupabaseStore:
    global _STORE
    if _STORE is None:
        _STORE = create_store()
    return _STORE


def set_store(store: SQLiteStore | SupabaseStore) -> None:
    """Override active store (used by test fixtures)."""
    global _STORE
    _STORE = store


def _extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


@app.get("/api/health")
def health() -> dict[str, Any]:
    store = get_store()
    return {
        "status": "ok",
        "service": "sqlrag",
        "storage_backend": store.backend_name,
        "gemini_configured": bool((os.getenv("GEMINI_API_KEY") or "").strip()),
    }


@app.post("/api/query", response_model=QueryResponse)
def run_query(payload: QueryRequest, request: Request) -> QueryResponse:
    store = get_store()
    workspace_id = store.ensure_workspace(payload.session_key)
    request_id = f"req_{uuid.uuid4().hex[:10]}"

    is_initial_preview = payload.skip_audit and not payload.custom_sql and not payload.byok_gemini_key
    if is_initial_preview:
        allow_llm, remaining = False, 8
    else:
        ip_hash = hash_ip(_extract_client_ip(request))
        allow_llm, remaining = store.consume_llm_quota(ip_hash)

    plan = plan_query(
        question=payload.question,
        dialect=payload.dialect,
        custom_sql=payload.custom_sql,
        byok_gemini_key=payload.byok_gemini_key,
        allow_llm=allow_llm,
    )

    ast_guard = AstGuardResult(
        allowed=True,
        decision="SKIPPED",
        reason="SQL branch skipped because planner classified request as UNSTRUCTURED_PGVECTOR.",
    )
    sql_result = SqlExecutionResult(executed=False)
    vector_hits = []
    vector_ms = 0.0
    vector_scope_note = ""

    if plan.route_mode in ("STRUCTURED_SQL", "HYBRID_SQL_PLUS_RAG"):
        ast_guard = validate_and_transpile_sql(plan.sql_query or "", dialect=payload.dialect)
        if not ast_guard.allowed:
            sql_result = SqlExecutionResult(executed=False, error=ast_guard.reason)
            answer_md, citations, _ = synthesize_grounded_answer(
                question=payload.question,
                route_mode=plan.route_mode,
                sql_result=sql_result,
                vector_hits=[],
            )
            store.save_audit(
                workspace_id,
                {
                    "request_id": request_id,
                    "question": payload.question,
                    "dialect": payload.dialect,
                    "route_mode": plan.route_mode,
                    "decision": ast_guard.decision,
                    "block_code": ast_guard.decision,
                    "logical_sql": plan.sql_query,
                    "answer_summary": ast_guard.reason,
                },
            )
            blocked_resp = QueryResponse(
                request_id=request_id,
                question=payload.question,
                dialect=payload.dialect,
                route_mode=plan.route_mode,
                planner_source=plan.planner_source,  # type: ignore[arg-type]
                planner_rationale=plan.rationale,
                ast_guard=ast_guard,
                sql_result=sql_result,
                vector_hits=[],
                vector_ms=0.0,
                vector_scope_note="Vector branch skipped because SQL AST Guard blocked the query.",
                answer_markdown=answer_md,
                citations=citations,
                proposed_outbox=[],
                rate_limit_remaining=remaining,
                storage_backend=store.effective_backend,
            )
            return JSONResponse(status_code=403, content=blocked_resp.model_dump())

        try:
            cols, rows, sql_ms = store.execute_readonly_sql(ast_guard.logical_sql or "", workspace_id)
            matched_ids: list[str] = []
            for row in rows:
                acct_id = row.get("account_id")
                if acct_id and str(acct_id) not in matched_ids:
                    matched_ids.append(str(acct_id))
            sql_result = SqlExecutionResult(
                executed=True,
                columns=cols,
                rows=rows,
                row_count=len(rows),
                matched_account_ids=matched_ids,
                sql_ms=sql_ms,
            )
        except (sqlite3.Error, httpx.HTTPError, ValueError, RuntimeError) as exc:
            sql_result = SqlExecutionResult(executed=False, error=f"SQL execution rejected: {exc}")

    if plan.route_mode == "UNSTRUCTURED_PGVECTOR":
        query_vec = embed_text(payload.question)
        vector_hits, vector_ms = store.search_chunks(
            query_vec=query_vec,
            account_ids=None,
            top_k=payload.top_k,
            include_global=True,
            workspace_id=workspace_id,
        )
        vector_scope_note = "Unscoped policy + contract cosine search (UNSTRUCTURED_PGVECTOR)."
    elif plan.route_mode == "HYBRID_SQL_PLUS_RAG" and sql_result.executed:
        query_vec = embed_text(payload.question)
        if sql_result.matched_account_ids:
            vector_hits, vector_ms = store.search_chunks(
                query_vec=query_vec,
                account_ids=sql_result.matched_account_ids,
                top_k=payload.top_k,
                include_global=False,
                workspace_id=workspace_id,
            )
            vector_scope_note = (
                f"Entity-scoped pgvector search filtered strictly to WHERE account_id = ANY("
                f"{', '.join(sql_result.matched_account_ids)})."
            )
        else:
            vector_hits, vector_ms = store.search_chunks(
                query_vec=query_vec,
                account_ids=[],
                top_k=2,
                include_global=True,
                workspace_id=workspace_id,
            )
            vector_scope_note = (
                "Zero-row hybrid guard: SQL returned 0 account IDs; skipped tenant chunks and returned global policy only."
            )
    else:
        vector_scope_note = "Vector branch skipped for pure STRUCTURED_SQL route."

    answer_md, citations, raw_proposals = synthesize_grounded_answer(
        question=payload.question,
        route_mode=plan.route_mode,
        sql_result=sql_result,
        vector_hits=vector_hits,
    )
    proposed_outbox = store.create_outbox_proposals(workspace_id, raw_proposals) if raw_proposals else []

    if not is_initial_preview:
        store.save_audit(
            workspace_id,
            {
                "request_id": request_id,
                "question": payload.question,
                "dialect": payload.dialect,
                "route_mode": plan.route_mode,
                "decision": ast_guard.decision,
                "logical_sql": ast_guard.logical_sql,
                "postgres_sql": ast_guard.postgres_sql,
                "mysql_sql": ast_guard.mysql_sql,
                "sql_ms": sql_result.sql_ms,
                "vector_ms": vector_ms,
                "matched_account_ids": sql_result.matched_account_ids,
                "sql_row_count": sql_result.row_count,
                "chunk_count": len(vector_hits),
                "answer_summary": answer_md,
            },
        )

    return QueryResponse(
        request_id=request_id,
        question=payload.question,
        dialect=payload.dialect,
        route_mode=plan.route_mode,
        planner_source=plan.planner_source,  # type: ignore[arg-type]
        planner_rationale=plan.rationale,
        ast_guard=ast_guard,
        sql_result=sql_result,
        vector_hits=vector_hits,
        vector_ms=vector_ms,
        vector_scope_note=vector_scope_note,
        answer_markdown=answer_md,
        citations=citations,
        proposed_outbox=proposed_outbox,
        rate_limit_remaining=remaining,
        storage_backend=store.effective_backend,
    )


@app.get("/api/schema")
def get_schema(session_key: str = "demo-default") -> dict[str, Any]:
    store = get_store()
    workspace_id = store.ensure_workspace(session_key)
    summary = store.get_schema_summary(workspace_id)
    summary["storage_backend"] = store.backend_name
    return summary


def _validate_csv_rows(kind: str, rows: list[dict[str, Any]]) -> None:
    """Validate CSV field types and date formats before persistence."""
    for row_idx, row in enumerate(rows, start=1):
        for key, val in row.items():
            if key is None:
                raise HTTPException(status_code=400, detail=f"Row {row_idx} has extra unmapped CSV columns.")
            if key != "resolved" and not str(val or "").strip():
                raise HTTPException(status_code=400, detail=f"Row {row_idx} column '{key}' cannot be empty.")

        if kind == "accounts_csv":
            try:
                arr = float(row["arr_eur"])
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=400, detail=f"Row {row_idx} invalid arr_eur '{row['arr_eur']}': must be a number."
                ) from exc
            if not math.isfinite(arr) or arr < 0:
                raise HTTPException(status_code=400, detail=f"Row {row_idx} arr_eur must be non-negative.")

        if kind == "incidents_csv":
            try:
                mins = int(row["downtime_minutes"])
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"Row {row_idx} invalid downtime_minutes '{row['downtime_minutes']}': must be an integer.",
                ) from exc
            if mins < 0:
                raise HTTPException(status_code=400, detail=f"Row {row_idx} downtime_minutes must be >= 0.")
            try:
                datetime.strptime(str(row["occurred_at"]).strip(), "%Y-%m-%d")
            except ValueError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"Row {row_idx} invalid occurred_at '{row['occurred_at']}': expected YYYY-MM-DD.",
                ) from exc

        if kind == "invoices_csv":
            try:
                amt = float(row["amount_eur"])
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=400, detail=f"Row {row_idx} invalid amount_eur '{row['amount_eur']}': must be a number."
                ) from exc
            if not math.isfinite(amt) or amt < 0:
                raise HTTPException(status_code=400, detail=f"Row {row_idx} amount_eur must be non-negative.")
            try:
                datetime.strptime(str(row["issued_at"]).strip(), "%Y-%m-%d")
            except ValueError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"Row {row_idx} invalid issued_at '{row['issued_at']}': expected YYYY-MM-DD.",
                ) from exc


@app.post("/api/ingest")
def ingest_data(payload: IngestRequest) -> dict[str, Any]:
    store = get_store()
    workspace_id = store.ensure_workspace(payload.session_key)

    if payload.kind == "contract_markdown":
        pieces = chunk_markdown_document(payload.content)
        if not pieces:
            raise HTTPException(status_code=400, detail="Markdown document produced zero non-empty chunks.")
        chunks = [
            {
                "chunk_id": f"CHK-USR-{uuid.uuid4().hex[:8].upper()}",
                "account_id": payload.account_id.strip() if payload.account_id and payload.account_id.strip() else None,
                "doc_title": payload.doc_title.strip(),
                "section_ref": section_ref,
                "content": body,
            }
            for section_ref, body in pieces
        ]
        count = store.ingest_chunks(workspace_id, chunks)
        return {"ingested": count, "kind": payload.kind, "storage_backend": store.backend_name}

    reader = csv.DictReader(io.StringIO(payload.content.strip()))
    rows = [
        {str(k).strip(): str(v).strip() for k, v in r.items() if k is not None}
        for r in reader
        if any(str(v or "").strip() for v in r.values())
    ]
    if not rows:
        raise HTTPException(status_code=400, detail="CSV input contains zero data rows.")

    required_cols = {
        "accounts_csv": {"account_id", "name", "country", "segment", "arr_eur", "sla_tier", "status"},
        "incidents_csv": {"incident_id", "account_id", "severity", "quarter", "downtime_minutes", "root_cause", "occurred_at"},
        "invoices_csv": {"invoice_id", "account_id", "quarter", "amount_eur", "status", "issued_at"},
    }[payload.kind]

    missing = required_cols - set(rows[0].keys())
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing required CSV columns: {', '.join(sorted(missing))}")

    _validate_csv_rows(payload.kind, rows)

    try:
        if payload.kind == "accounts_csv":
            count = store.ingest_accounts(workspace_id, rows)
        elif payload.kind == "incidents_csv":
            count = store.ingest_incidents(workspace_id, rows)
        else:
            count = store.ingest_invoices(workspace_id, rows)
    except (sqlite3.Error, httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Database rejected ingested rows: {exc}") from exc

    return {"ingested": count, "kind": payload.kind, "storage_backend": store.backend_name}


@app.get("/api/history")
def get_history(session_key: str = "demo-default") -> dict[str, Any]:
    store = get_store()
    workspace_id = store.ensure_workspace(session_key)
    audits, outbox = store.get_history(workspace_id)
    return {
        "audits": audits,
        "outbox": [o.model_dump() for o in outbox],
        "storage_backend": store.backend_name,
    }


@app.post("/api/outbox/{proposal_id}/resolve")
def resolve_outbox_proposal(proposal_id: str, payload: OutboxActionRequest) -> dict[str, Any]:
    store = get_store()
    workspace_id = store.ensure_workspace(payload.session_key)

    webhook_status: str | None = None
    final_status = "APPROVED" if payload.action == "approve" else "REJECTED"

    if payload.action == "approve" and payload.webhook_url and payload.webhook_url.strip():
        ok, status_msg = dispatch_webhook_with_hmac(
            payload.webhook_url.strip(),
            {
                "event": "sqlrag.sla_credit_approved",
                "proposal_id": proposal_id,
                "operator_note": payload.operator_note,
            },
        )
        webhook_status = status_msg
        if ok:
            final_status = "DISPATCHED"

    updated = store.resolve_outbox(
        workspace_id=workspace_id,
        proposal_id=proposal_id,
        status=final_status,
        operator_note=payload.operator_note,
        webhook_status=webhook_status,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Outbox proposal not found in workspace.")
    return {"proposal": updated.model_dump()}


@app.get("/api/audit/export")
def export_audit_csv(session_key: str = "demo-default") -> Response:
    store = get_store()
    workspace_id = store.ensure_workspace(session_key)
    audits, _ = store.get_history(workspace_id)

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(
        [
            "request_id",
            "created_at",
            "dialect",
            "route_mode",
            "decision",
            "sql_ms",
            "vector_ms",
            "sql_row_count",
            "chunk_count",
            "matched_account_ids",
            "question",
            "logical_sql",
        ]
    )
    for row in audits:
        writer.writerow(
            [
                row.get("request_id", ""),
                row.get("created_at", ""),
                row.get("dialect", ""),
                row.get("route_mode", ""),
                row.get("decision", ""),
                row.get("sql_ms", 0),
                row.get("vector_ms", 0),
                row.get("sql_row_count", 0),
                row.get("chunk_count", 0),
                ";".join(row.get("matched_account_ids") or []),
                row.get("question", ""),
                row.get("logical_sql") or "",
            ]
        )

    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="sqlrag_audit_ledger.csv"'},
    )
