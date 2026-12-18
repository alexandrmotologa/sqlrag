"""Gemini schema-validated AI client and anti-SSRF webhook dispatcher."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import socket
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

from sqlrag.models import Dialect, RouteMode


class LLMPlanOutput(BaseModel):
    """Strict structured output expected from Gemini NL-to-SQL planner."""

    route_mode: RouteMode
    sql_query: str | None = Field(default=None, max_length=3500)
    rationale: str = Field(..., min_length=3, max_length=400)


_SYSTEM_PLANNER_PROMPT = """You are sqlrag's query planner. Given a user question and target SQL dialect (postgresql or mysql), classify the request into:
- STRUCTURED_SQL: pure numeric, count, sum, filter, or list questions on relational tables
- UNSTRUCTURED_PGVECTOR: pure policy, SLA definition, force majeure, or contract clause questions
- HYBRID_SQL_PLUS_RAG: questions asking for metrics/accounts from SQL tables PLUS contract terms, penalties, credit %, or grace periods

Allowed tables and columns:
- accounts(account_id, name, country, segment, arr_eur, sla_tier, status, created_at)
- subscriptions(subscription_id, account_id, plan_code, mrr_eur, uptime_commitment_pct, renewal_quarter, auto_renew)
- invoices(invoice_id, account_id, quarter, amount_eur, status, issued_at)
- incidents(incident_id, account_id, severity, quarter, downtime_minutes, root_cause, resolved, occurred_at)

Rules:
1. If route_mode is STRUCTURED_SQL or HYBRID_SQL_PLUS_RAG, output a single read-only SELECT query referencing only the allowed tables and columns, always including a.account_id and a.name when querying accounts so pgvector retrieval can filter by account_id.
2. Always include LIMIT <= 100. Never emit DROP, DELETE, UPDATE, INSERT, or semicolons.
3. Return strict JSON matching: {"route_mode": "...", "sql_query": "..." | null, "rationale": "..."}."""


def plan_with_gemini(
    question: str,
    dialect: Dialect,
    api_key: str | None = None,
) -> LLMPlanOutput | None:
    """Invoke Gemini with strict Pydantic response validation; return None on fallback."""
    key = (api_key or os.getenv("GEMINI_API_KEY") or "").strip()
    if not key:
        return None

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "system_instruction": {"parts": [{"text": _SYSTEM_PLANNER_PROMPT}]},
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": f"Dialect: {dialect}\nQuestion: {question}\nReturn JSON only.",
                    }
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }

    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(endpoint, params={"key": key}, json=payload)
            resp.raise_for_status()
            data = resp.json()
        raw_text = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
        )
        parsed_json = json.loads(raw_text)
        return LLMPlanOutput.model_validate(parsed_json)
    except (httpx.HTTPError, json.JSONDecodeError, ValueError, KeyError, TypeError):
        return None


def validate_webhook_url(raw_url: str) -> tuple[bool, str]:
    """Validate outbound webhook URLs against SSRF, private IPs, and non-HTTPS targets."""
    url = (raw_url or "").strip()
    if not url:
        return False, "Webhook URL is empty."

    parsed = urlparse(url)
    if parsed.scheme.lower() != "https":
        return False, "Only HTTPS webhook URLs are permitted."

    host = (parsed.hostname or "").strip().lower()
    if not host or host in {"localhost", "metadata.google.internal", "169.254.169.254"}:
        return False, "Loopback or metadata hosts are blocked."

    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return False, f"Unable to resolve webhook host '{host}'."

    for info in infos:
        ip_str = info[4][0]
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_reserved
            or ip_obj.is_multicast
            or ip_obj.is_unspecified
        ):
            return False, f"Blocked non-public IP address '{ip_str}' for webhook target."

    return True, "Valid public HTTPS webhook endpoint."


def dispatch_webhook_with_hmac(url: str, payload: dict[str, object]) -> tuple[bool, str]:
    """Send an HMAC-SHA256 signed JSON webhook after SSRF verification."""
    ok, reason = validate_webhook_url(url)
    if not ok:
        return False, f"BLOCKED_SSRF: {reason}"

    body_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    secret = (os.getenv("SQLRAG_WEBHOOK_HMAC_SECRET") or os.getenv("SQLRAG_SERVER_SECRET") or "sqlrag-dev").encode("utf-8")
    signature = hmac.new(secret, body_bytes, hashlib.sha256).hexdigest()

    headers = {
        "Content-Type": "application/json",
        "X-Sqlrag-Signature": f"sha256={signature}",
    }

    try:
        with httpx.Client(timeout=5.0, follow_redirects=False) as client:
            resp = client.post(url, content=body_bytes, headers=headers)
        if 200 <= resp.status_code < 300:
            return True, f"DISPATCHED_HTTP_{resp.status_code}"
        return False, f"WEBHOOK_HTTP_{resp.status_code}"
    except httpx.HTTPError as exc:
        return False, f"WEBHOOK_ERROR_{exc.__class__.__name__}"
