"""Integration tests for dual-plane routing, entity-scoped vector search, and FastAPI endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from sqlrag.ai_client import validate_webhook_url
from sqlrag.server import app, set_store
from sqlrag.storage import SQLiteStore


def _setup_client() -> TestClient:
    set_store(SQLiteStore(db_path=":memory:"))
    return TestClient(app)


def test_health_and_schema_endpoints() -> None:
    client = _setup_client()
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    schema = client.get("/api/schema")
    assert schema.status_code == 200
    data = schema.json()
    assert data["counts"]["accounts"] == 6
    assert data["counts"]["incidents"] == 16
    assert data["counts"]["doc_chunks"] == 10


def test_hybrid_german_p1_query_scopes_pgvector_strictly_to_matched_ids() -> None:
    client = _setup_client()
    resp = client.post(
        "/api/query",
        json={
            "question": "Which German accounts logged more than 2 P1 incidents in Q4, what ARR is at risk, and what SLA credit applies in their contract?",
            "dialect": "postgresql",
            "session_key": "test-hybrid",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["route_mode"] == "HYBRID_SQL_PLUS_RAG"
    assert body["ast_guard"]["allowed"] is True
    assert set(body["sql_result"]["matched_account_ids"]) == {"ACC-101", "ACC-102"}
    assert body["sql_result"]["row_count"] == 2
    assert len(body["vector_hits"]) >= 2
    for hit in body["vector_hits"]:
        assert hit["account_id"] in {"ACC-101", "ACC-102"}
    assert len(body["proposed_outbox"]) == 2
    assert "RheinCloud" in body["answer_markdown"]
    assert "BavariaPay" in body["answer_markdown"]


def test_zero_row_hybrid_query_does_not_leak_other_account_chunks() -> None:
    client = _setup_client()
    resp = client.post(
        "/api/query",
        json={
            "question": "Which accounts logged more than 99 P1 incidents in Q4 and what SLA credit applies?",
            "dialect": "mysql",
            "session_key": "test-zero-row",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["sql_result"]["row_count"] == 0
    for hit in body["vector_hits"]:
        assert hit["account_id"] is None


def test_sql_injection_returns_403_and_logs_audit() -> None:
    client = _setup_client()
    resp = client.post(
        "/api/query",
        json={
            "question": "List accounts; DROP TABLE invoices--",
            "dialect": "postgresql",
            "session_key": "test-sqli",
        },
    )
    assert resp.status_code == 403
    body = resp.json()
    assert body["ast_guard"]["allowed"] is False
    assert body["ast_guard"]["decision"] in {"BLOCKED_MULTI_STATEMENT", "BLOCKED_DDL_MUTATION"}

    history = client.get("/api/history", params={"session_key": "test-sqli"})
    assert history.status_code == 200
    audits = history.json()["audits"]
    assert any(a["block_code"] == body["ast_guard"]["decision"] for a in audits)


def test_custom_ingest_and_outbox_human_gate_and_ssrf_guard() -> None:
    client = _setup_client()
    ing = client.post(
        "/api/ingest",
        json={
            "session_key": "test-ingest",
            "kind": "contract_markdown",
            "doc_title": "RheinCloud Addendum 2027",
            "account_id": "ACC-101",
            "content": "# Section 11 - Escalation\nEnterprise P1 remediation requires 15-minute CTO paging.",
        },
    )
    assert ing.status_code == 200
    assert ing.json()["ingested"] == 1

    # Trigger proposal and approve via Human Gate
    q = client.post(
        "/api/query",
        json={
            "question": "Which German accounts logged more than 2 P1 incidents in Q4 and what SLA credit applies?",
            "session_key": "test-ingest",
        },
    )
    proposals = q.json()["proposed_outbox"]
    assert len(proposals) >= 1
    pid = proposals[0]["id"]

    # Verify SSRF protection rejects private/metadata URLs
    ok_local, _ = validate_webhook_url("http://127.0.0.1:8000/hook")
    assert not ok_local
    ok_meta, _ = validate_webhook_url("https://169.254.169.254/latest/meta-data")
    assert not ok_meta

    res = client.post(
        f"/api/outbox/{pid}/resolve",
        json={"session_key": "test-ingest", "action": "approve", "operator_note": "Verified Q4 P1 logs"},
    )
    assert res.status_code == 200
    assert res.json()["proposal"]["status"] == "APPROVED"

    csv_resp = client.get("/api/audit/export", params={"session_key": "test-ingest"})
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "request_id" in csv_resp.text


def test_invoices_include_deduped_arr_and_skip_audit_flag() -> None:
    client = _setup_client()
    inv = client.post(
        "/api/query",
        json={
            "question": "Show overdue or open Q4 invoices with account ARR and what billing grace or credit offset rules apply in their contract.",
            "dialect": "postgresql",
            "session_key": "test-inv-arr",
            "skip_audit": True,
        },
    )
    assert inv.status_code == 200
    data = inv.json()
    assert "arr_eur" in data["sql_result"]["columns"]
    assert "EUR 0.00 ARR in scope" not in data["answer_markdown"]
    assert data["proposed_outbox"] == []

    hist = client.get("/api/history", params={"session_key": "test-inv-arr"})
    assert hist.json()["audits"] == []


def test_ingest_rejects_malformed_csv_types_with_400() -> None:
    client = _setup_client()
    bad_arr = client.post(
        "/api/ingest",
        json={
            "session_key": "test-bad-csv",
            "kind": "accounts_csv",
            "content": "account_id,name,country,segment,arr_eur,sla_tier,status\nACC-999,Bad Co,DE,Enterprise,not_a_number,Standard,Active",
        },
    )
    assert bad_arr.status_code == 400
    assert "arr_eur" in bad_arr.json()["detail"]

    bad_date = client.post(
        "/api/ingest",
        json={
            "session_key": "test-bad-csv",
            "kind": "incidents_csv",
            "content": "incident_id,account_id,severity,quarter,downtime_minutes,root_cause,occurred_at\nINC-999,ACC-101,P1,Q4,30,Timeout,18-12-2026",
        },
    )
    assert bad_date.status_code == 400
    assert "occurred_at" in bad_date.json()["detail"]


def test_sla_threshold_respects_tiered_and_min_counts() -> None:
    from sqlrag.synthesizer import _evaluate_credit_pct

    elbe = "Service credits apply only when Priority-1 incidents exceed 2 per quarter (10% credit tier); single-incident quarters carry no financial credit."
    assert _evaluate_credit_pct(elbe, 1) is None
    assert _evaluate_credit_pct(elbe, 3) == 10.0

    isar = "Two P1 outages in a quarter trigger a 5% warning credit; more than two P1 outages escalate to a 20% SLA credit."
    assert _evaluate_credit_pct(isar, 1) is None
    assert _evaluate_credit_pct(isar, 2) == 5.0
    assert _evaluate_credit_pct(isar, 3) == 20.0
