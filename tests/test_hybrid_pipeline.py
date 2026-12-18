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
