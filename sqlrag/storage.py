"""Persistence adapters for SQLite WAL (local/tests) and Supabase Postgres + pgvector."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import sqlglot
from sqlglot import exp

from sqlrag.models import OutboxProposal, VectorChunkHit
from sqlrag.retriever import cosine_similarity, embed_text, format_pgvector
from sqlrag.seed import (
    DEMO_SESSION_KEY,
    DEMO_WORKSPACE_ID,
    SEED_ACCOUNTS,
    SEED_CHUNKS,
    SEED_INCIDENTS,
    SEED_INVOICES,
    SEED_SUBSCRIPTIONS,
)
from sqlrag.sql_guard import ALLOWED_TABLES

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _wrap_sql_with_workspace_ctes(logical_sql: str, target_dialect: str, ws_ids: tuple[str, ...]) -> str:
    """Wrap validated logical SQL in workspace-scoped CTEs via sqlglot AST."""
    tree = sqlglot.parse_one(logical_sql, read="postgres")
    ws_list = ", ".join(f"'{wid}'" for wid in ws_ids)

    cte_defs = [
        (
            "accounts",
            (
                "SELECT account_id, name, country, segment, arr_eur, sla_tier, status, created_at "
                f"FROM sqlrag_accounts WHERE workspace_id IN ({ws_list})"
            ),
        ),
        (
            "subscriptions",
            (
                "SELECT subscription_id, account_id, plan_code, mrr_eur, uptime_commitment_pct, renewal_quarter, auto_renew "
                f"FROM sqlrag_subscriptions WHERE workspace_id IN ({ws_list})"
            ),
        ),
        (
            "invoices",
            (
                "SELECT invoice_id, account_id, quarter, amount_eur, status, issued_at "
                f"FROM sqlrag_invoices WHERE workspace_id IN ({ws_list})"
            ),
        ),
        (
            "incidents",
            (
                "SELECT incident_id, account_id, severity, quarter, downtime_minutes, root_cause, resolved, occurred_at "
                f"FROM sqlrag_incidents WHERE workspace_id IN ({ws_list})"
            ),
        ),
    ]

    existing_with = tree.args.get("with")
    existing_ctes = list(existing_with.expressions) if existing_with else []
    new_ctes = [
        exp.CTE(
            this=sqlglot.parse_one(sql_str, read=target_dialect),
            alias=exp.TableAlias(this=exp.to_identifier(alias_name)),
        )
        for alias_name, sql_str in cte_defs
    ]
    tree.set("with", exp.With(expressions=new_ctes + existing_ctes))
    return tree.sql(dialect=target_dialect)


class SQLiteStore:
    """Thread-safe local SQLite WAL persistence with exact cosine vector search."""

    backend_name = "sqlite"

    @property
    def effective_backend(self) -> str:
        return self.backend_name

    def __init__(self, db_path: str | None = None) -> None:
        raw_path = db_path or os.getenv("SQLRAG_SQLITE_PATH", ".sqlrag/sqlrag.db")
        if raw_path != ":memory:":
            path_obj = Path(raw_path)
            try:
                path_obj.parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                path_obj = Path("/tmp/sqlrag.db")
                path_obj.parent.mkdir(parents=True, exist_ok=True)
            self.db_path = str(path_obj)
        else:
            self.db_path = ":memory:"

        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        if self.db_path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL;")
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._init_schema()
        self._ensure_demo_seed()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sqlrag_workspaces (
                id TEXT PRIMARY KEY,
                session_key TEXT UNIQUE NOT NULL,
                default_dialect TEXT NOT NULL DEFAULT 'postgresql',
                webhook_url TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sqlrag_accounts (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                account_id TEXT NOT NULL,
                name TEXT NOT NULL,
                country TEXT NOT NULL,
                segment TEXT NOT NULL,
                arr_eur REAL NOT NULL,
                sla_tier TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(workspace_id, account_id)
            );
            CREATE TABLE IF NOT EXISTS sqlrag_subscriptions (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                subscription_id TEXT NOT NULL,
                account_id TEXT NOT NULL,
                plan_code TEXT NOT NULL,
                mrr_eur REAL NOT NULL,
                uptime_commitment_pct REAL NOT NULL,
                renewal_quarter TEXT NOT NULL,
                auto_renew INTEGER NOT NULL,
                UNIQUE(workspace_id, subscription_id)
            );
            CREATE TABLE IF NOT EXISTS sqlrag_invoices (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                invoice_id TEXT NOT NULL,
                account_id TEXT NOT NULL,
                quarter TEXT NOT NULL,
                amount_eur REAL NOT NULL,
                status TEXT NOT NULL,
                issued_at TEXT NOT NULL,
                UNIQUE(workspace_id, invoice_id)
            );
            CREATE TABLE IF NOT EXISTS sqlrag_incidents (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                incident_id TEXT NOT NULL,
                account_id TEXT NOT NULL,
                severity TEXT NOT NULL,
                quarter TEXT NOT NULL,
                downtime_minutes INTEGER NOT NULL,
                root_cause TEXT NOT NULL,
                resolved INTEGER NOT NULL,
                occurred_at TEXT NOT NULL,
                UNIQUE(workspace_id, incident_id)
            );
            CREATE TABLE IF NOT EXISTS sqlrag_doc_chunks (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                chunk_id TEXT NOT NULL,
                account_id TEXT,
                doc_title TEXT NOT NULL,
                section_ref TEXT NOT NULL,
                content TEXT NOT NULL,
                embedding_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(workspace_id, chunk_id)
            );
            CREATE TABLE IF NOT EXISTS sqlrag_audit_log (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                request_id TEXT NOT NULL,
                question TEXT NOT NULL,
                dialect TEXT NOT NULL,
                route_mode TEXT NOT NULL,
                decision TEXT NOT NULL,
                block_code TEXT,
                logical_sql TEXT,
                postgres_sql TEXT,
                mysql_sql TEXT,
                sql_ms REAL NOT NULL DEFAULT 0,
                vector_ms REAL NOT NULL DEFAULT 0,
                matched_account_ids TEXT NOT NULL DEFAULT '[]',
                sql_row_count INTEGER NOT NULL DEFAULT 0,
                chunk_count INTEGER NOT NULL DEFAULT 0,
                answer_summary TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sqlrag_outbox (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                account_id TEXT NOT NULL,
                account_name TEXT NOT NULL,
                credit_pct REAL NOT NULL,
                credit_amount_eur REAL NOT NULL,
                sql_citation TEXT NOT NULL,
                contract_quote TEXT NOT NULL,
                status TEXT NOT NULL,
                operator_note TEXT,
                webhook_status TEXT,
                resolved_at TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sqlrag_rate_limits (
                scope_key TEXT NOT NULL,
                window_bucket TEXT NOT NULL,
                hit_count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(scope_key, window_bucket)
            );
            """
        )
        self._conn.commit()

    def _ensure_demo_seed(self) -> None:
        now = _utc_now_iso()
        self._conn.execute(
            "INSERT OR IGNORE INTO sqlrag_workspaces (id, session_key, default_dialect, created_at) VALUES (?, ?, ?, ?)",
            (DEMO_WORKSPACE_ID, DEMO_SESSION_KEY, "postgresql", now),
        )
        row = self._conn.execute(
            "SELECT COUNT(*) AS cnt FROM sqlrag_accounts WHERE workspace_id = ?", (DEMO_WORKSPACE_ID,)
        ).fetchone()
        if row and row["cnt"] > 0:
            return

        for acct in SEED_ACCOUNTS:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO sqlrag_accounts
                (id, workspace_id, account_id, name, country, segment, arr_eur, sla_tier, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    DEMO_WORKSPACE_ID,
                    acct["account_id"],
                    acct["name"],
                    acct["country"],
                    acct["segment"],
                    acct["arr_eur"],
                    acct["sla_tier"],
                    acct["status"],
                    acct["created_at"],
                ),
            )

        for sub in SEED_SUBSCRIPTIONS:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO sqlrag_subscriptions
                (id, workspace_id, subscription_id, account_id, plan_code, mrr_eur, uptime_commitment_pct, renewal_quarter, auto_renew)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    DEMO_WORKSPACE_ID,
                    sub["subscription_id"],
                    sub["account_id"],
                    sub["plan_code"],
                    sub["mrr_eur"],
                    sub["uptime_commitment_pct"],
                    sub["renewal_quarter"],
                    1 if sub["auto_renew"] else 0,
                ),
            )

        for inv in SEED_INVOICES:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO sqlrag_invoices
                (id, workspace_id, invoice_id, account_id, quarter, amount_eur, status, issued_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    DEMO_WORKSPACE_ID,
                    inv["invoice_id"],
                    inv["account_id"],
                    inv["quarter"],
                    inv["amount_eur"],
                    inv["status"],
                    inv["issued_at"],
                ),
            )

        for inc in SEED_INCIDENTS:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO sqlrag_incidents
                (id, workspace_id, incident_id, account_id, severity, quarter, downtime_minutes, root_cause, resolved, occurred_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    DEMO_WORKSPACE_ID,
                    inc["incident_id"],
                    inc["account_id"],
                    inc["severity"],
                    inc["quarter"],
                    inc["downtime_minutes"],
                    inc["root_cause"],
                    1 if inc["resolved"] else 0,
                    inc["occurred_at"],
                ),
            )

        for chk in SEED_CHUNKS:
            vec = embed_text(f"{chk['doc_title']} {chk['section_ref']} {chk['content']}")
            self._conn.execute(
                """
                INSERT OR IGNORE INTO sqlrag_doc_chunks
                (id, workspace_id, chunk_id, account_id, doc_title, section_ref, content, embedding_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    DEMO_WORKSPACE_ID,
                    chk["chunk_id"],
                    chk["account_id"],
                    chk["doc_title"],
                    chk["section_ref"],
                    chk["content"],
                    json.dumps(vec),
                    now,
                ),
            )
        self._conn.commit()

    def ensure_workspace(self, session_key: str) -> str:
        clean = (session_key or DEMO_SESSION_KEY).strip()[:120] or DEMO_SESSION_KEY
        if clean == DEMO_SESSION_KEY:
            return DEMO_WORKSPACE_ID
        row = self._conn.execute(
            "SELECT id FROM sqlrag_workspaces WHERE session_key = ?", (clean,)
        ).fetchone()
        if row:
            return str(row["id"])
        ws_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"sqlrag:{clean}"))
        self._conn.execute(
            "INSERT OR IGNORE INTO sqlrag_workspaces (id, session_key, default_dialect, created_at) VALUES (?, ?, ?, ?)",
            (ws_id, clean, "postgresql", _utc_now_iso()),
        )
        self._conn.commit()
        return ws_id

    def _scope_ws_ids(self, workspace_id: str) -> tuple[str, ...]:
        if workspace_id == DEMO_WORKSPACE_ID:
            return (DEMO_WORKSPACE_ID,)
        return (DEMO_WORKSPACE_ID, workspace_id)

    def execute_readonly_sql(self, logical_sql: str, workspace_id: str) -> tuple[list[str], list[dict[str, Any]], float]:
        t0 = time.perf_counter()
        ws_ids = self._scope_ws_ids(workspace_id)
        sqlite_sql = _wrap_sql_with_workspace_ctes(logical_sql, "sqlite", ws_ids)
        self._conn.execute("PRAGMA query_only = ON;")
        try:
            cur = self._conn.execute(sqlite_sql)
            columns = [desc[0] for desc in (cur.description or [])]
            rows = [dict(r) for r in cur.fetchall()]
        finally:
            self._conn.execute("PRAGMA query_only = OFF;")
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return columns, rows, elapsed_ms

    def search_chunks(
        self,
        query_vec: list[float],
        account_ids: list[str] | None,
        top_k: int,
        include_global: bool,
        workspace_id: str,
    ) -> tuple[list[VectorChunkHit], float]:
        t0 = time.perf_counter()
        ws_ids = self._scope_ws_ids(workspace_id)
        placeholders = ",".join("?" for _ in ws_ids)
        rows = self._conn.execute(
            f"SELECT chunk_id, account_id, doc_title, section_ref, content, embedding_json "
            f"FROM sqlrag_doc_chunks WHERE workspace_id IN ({placeholders})",
            ws_ids,
        ).fetchall()

        hits: list[VectorChunkHit] = []
        acct_set = set(account_ids) if account_ids is not None else None
        for row in rows:
            acct = row["account_id"]
            scope_type: str = "ENTITY_SCOPED"
            if acct_set is not None:
                if len(acct_set) > 0:
                    if acct not in acct_set:
                        continue
                else:
                    if not (include_global and acct is None):
                        continue
                    scope_type = "GLOBAL_FALLBACK"
            elif acct is None:
                scope_type = "GLOBAL_POLICY"

            vec = json.loads(row["embedding_json"])
            sim = round(cosine_similarity(query_vec, vec), 4)
            hits.append(
                VectorChunkHit(
                    chunk_id=row["chunk_id"],
                    account_id=acct,
                    doc_title=row["doc_title"],
                    section_ref=row["section_ref"],
                    content=row["content"],
                    similarity=sim,
                    scope_type=scope_type,  # type: ignore[arg-type]
                )
            )

        hits.sort(key=lambda h: h.similarity, reverse=True)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return hits[:top_k], elapsed_ms

    def consume_llm_quota(self, ip_hash: str) -> tuple[bool, int]:
        now = datetime.now(UTC)
        minute_bucket = f"{now:%Y%m%d%H}:{now.minute // 2:02d}"
        day_bucket = f"{now:%Y%m%d}"

        def _inc(scope_key: str, bucket: str) -> int:
            self._conn.execute(
                """
                INSERT INTO sqlrag_rate_limits (scope_key, window_bucket, hit_count)
                VALUES (?, ?, 1)
                ON CONFLICT(scope_key, window_bucket) DO UPDATE SET hit_count = hit_count + 1
                """,
                (scope_key, bucket),
            )
            r = self._conn.execute(
                "SELECT hit_count FROM sqlrag_rate_limits WHERE scope_key = ? AND window_bucket = ?",
                (scope_key, bucket),
            ).fetchone()
            return int(r["hit_count"]) if r else 1

        burst = _inc(f"ip:{ip_hash}", minute_bucket)
        daily_ip = _inc(f"ipday:{ip_hash}", day_bucket)
        daily_global = _inc("global", day_bucket)
        self._conn.commit()
        allowed = burst <= 8 and daily_ip <= 35 and daily_global <= 150
        remaining = max(0, 8 - burst)
        return allowed, remaining

    def save_audit(self, workspace_id: str, entry: dict[str, Any]) -> None:
        self._conn.execute(
            """
            INSERT INTO sqlrag_audit_log
            (id, workspace_id, request_id, question, dialect, route_mode, decision, block_code,
             logical_sql, postgres_sql, mysql_sql, sql_ms, vector_ms, matched_account_ids,
             sql_row_count, chunk_count, answer_summary, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                workspace_id,
                entry["request_id"],
                entry["question"],
                entry["dialect"],
                entry["route_mode"],
                entry["decision"],
                entry.get("block_code"),
                entry.get("logical_sql"),
                entry.get("postgres_sql"),
                entry.get("mysql_sql"),
                entry.get("sql_ms", 0.0),
                entry.get("vector_ms", 0.0),
                json.dumps(entry.get("matched_account_ids", [])),
                entry.get("sql_row_count", 0),
                entry.get("chunk_count", 0),
                entry.get("answer_summary", "")[:600],
                _utc_now_iso(),
            ),
        )
        self._conn.commit()

    def create_outbox_proposals(self, workspace_id: str, proposals: list[dict[str, Any]]) -> list[OutboxProposal]:
        created: list[OutboxProposal] = []
        now = _utc_now_iso()
        for prop in proposals:
            existing = self._conn.execute(
                "SELECT * FROM sqlrag_outbox WHERE workspace_id = ? AND account_id = ? AND status = 'PENDING_APPROVAL' LIMIT 1",
                (workspace_id, prop["account_id"]),
            ).fetchone()
            if existing:
                created.append(OutboxProposal(**dict(existing)))
                continue

            pid = str(uuid.uuid4())
            self._conn.execute(
                """
                INSERT INTO sqlrag_outbox
                (id, workspace_id, account_id, account_name, credit_pct, credit_amount_eur,
                 sql_citation, contract_quote, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING_APPROVAL', ?)
                """,
                (
                    pid,
                    workspace_id,
                    prop["account_id"],
                    prop["account_name"],
                    prop["credit_pct"],
                    prop["credit_amount_eur"],
                    prop["sql_citation"],
                    prop["contract_quote"],
                    now,
                ),
            )
            created.append(
                OutboxProposal(
                    id=pid,
                    account_id=prop["account_id"],
                    account_name=prop["account_name"],
                    credit_pct=prop["credit_pct"],
                    credit_amount_eur=prop["credit_amount_eur"],
                    sql_citation=prop["sql_citation"],
                    contract_quote=prop["contract_quote"],
                    status="PENDING_APPROVAL",
                    created_at=now,
                )
            )
        self._conn.commit()
        return created

    def resolve_outbox(
        self, workspace_id: str, proposal_id: str, status: str, operator_note: str, webhook_status: str | None
    ) -> OutboxProposal | None:
        now = _utc_now_iso()
        self._conn.execute(
            """
            UPDATE sqlrag_outbox
            SET status = ?, operator_note = ?, webhook_status = ?, resolved_at = ?
            WHERE id = ? AND workspace_id = ?
            """,
            (status, operator_note, webhook_status, now, proposal_id, workspace_id),
        )
        self._conn.commit()
        row = self._conn.execute(
            "SELECT * FROM sqlrag_outbox WHERE id = ? AND workspace_id = ?", (proposal_id, workspace_id)
        ).fetchone()
        return OutboxProposal(**dict(row)) if row else None

    def get_history(self, workspace_id: str) -> tuple[list[dict[str, Any]], list[OutboxProposal]]:
        ws_ids = self._scope_ws_ids(workspace_id)
        placeholders = ",".join("?" for _ in ws_ids)
        audits = [
            {
                **dict(r),
                "matched_account_ids": json.loads(r["matched_account_ids"] or "[]"),
            }
            for r in self._conn.execute(
                f"SELECT * FROM sqlrag_audit_log WHERE workspace_id IN ({placeholders}) ORDER BY created_at DESC LIMIT 60",
                ws_ids,
            ).fetchall()
        ]
        outbox = [
            OutboxProposal(**dict(r))
            for r in self._conn.execute(
                f"SELECT * FROM sqlrag_outbox WHERE workspace_id IN ({placeholders}) ORDER BY created_at DESC LIMIT 40",
                ws_ids,
            ).fetchall()
        ]
        return audits, outbox

    def get_schema_summary(self, workspace_id: str) -> dict[str, Any]:
        ws_ids = self._scope_ws_ids(workspace_id)
        placeholders = ",".join("?" for _ in ws_ids)
        counts: dict[str, int] = {}
        for tbl in ("accounts", "subscriptions", "invoices", "incidents", "doc_chunks"):
            r = self._conn.execute(
                f"SELECT COUNT(*) AS cnt FROM sqlrag_{tbl} WHERE workspace_id IN ({placeholders})", ws_ids
            ).fetchone()
            counts[tbl] = int(r["cnt"]) if r else 0

        sample_accounts = [
            dict(r)
            for r in self._conn.execute(
                f"SELECT account_id, name, country, segment, arr_eur, sla_tier, status "
                f"FROM sqlrag_accounts WHERE workspace_id IN ({placeholders}) ORDER BY arr_eur DESC LIMIT 8",
                ws_ids,
            ).fetchall()
        ]
        sample_chunks = [
            dict(r)
            for r in self._conn.execute(
                f"SELECT chunk_id, account_id, doc_title, section_ref, content "
                f"FROM sqlrag_doc_chunks WHERE workspace_id IN ({placeholders}) ORDER BY created_at DESC LIMIT 8",
                ws_ids,
            ).fetchall()
        ]
        return {
            "tables": {k: sorted(v) for k, v in ALLOWED_TABLES.items()},
            "counts": counts,
            "vector_index": {"engine": "sqlite-cosine-384", "dimensions": 384, "metric": "cosine"},
            "sample_accounts": sample_accounts,
            "sample_chunks": sample_chunks,
        }

    def ingest_accounts(self, workspace_id: str, rows: list[dict[str, Any]]) -> int:
        now = _utc_now_iso()
        for r in rows:
            self._conn.execute(
                """
                INSERT INTO sqlrag_accounts
                (id, workspace_id, account_id, name, country, segment, arr_eur, sla_tier, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, account_id) DO UPDATE SET
                    name = excluded.name, country = excluded.country, segment = excluded.segment,
                    arr_eur = excluded.arr_eur, sla_tier = excluded.sla_tier, status = excluded.status
                """,
                (
                    str(uuid.uuid4()),
                    workspace_id,
                    r["account_id"],
                    r["name"],
                    r["country"],
                    r["segment"],
                    float(r["arr_eur"]),
                    r["sla_tier"],
                    r["status"],
                    now,
                ),
            )
        self._conn.commit()
        return len(rows)

    def ingest_incidents(self, workspace_id: str, rows: list[dict[str, Any]]) -> int:
        for r in rows:
            self._conn.execute(
                """
                INSERT INTO sqlrag_incidents
                (id, workspace_id, incident_id, account_id, severity, quarter, downtime_minutes, root_cause, resolved, occurred_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, incident_id) DO UPDATE SET
                    severity = excluded.severity, quarter = excluded.quarter,
                    downtime_minutes = excluded.downtime_minutes, root_cause = excluded.root_cause
                """,
                (
                    str(uuid.uuid4()),
                    workspace_id,
                    r["incident_id"],
                    r["account_id"],
                    r["severity"],
                    r["quarter"],
                    int(r["downtime_minutes"]),
                    r["root_cause"],
                    1 if str(r.get("resolved", "true")).lower() in ("1", "true", "yes") else 0,
                    r["occurred_at"],
                ),
            )
        self._conn.commit()
        return len(rows)

    def ingest_invoices(self, workspace_id: str, rows: list[dict[str, Any]]) -> int:
        for r in rows:
            self._conn.execute(
                """
                INSERT INTO sqlrag_invoices
                (id, workspace_id, invoice_id, account_id, quarter, amount_eur, status, issued_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, invoice_id) DO UPDATE SET
                    amount_eur = excluded.amount_eur, status = excluded.status
                """,
                (
                    str(uuid.uuid4()),
                    workspace_id,
                    r["invoice_id"],
                    r["account_id"],
                    r["quarter"],
                    float(r["amount_eur"]),
                    r["status"],
                    r["issued_at"],
                ),
            )
        self._conn.commit()
        return len(rows)

    def ingest_chunks(self, workspace_id: str, chunks: list[dict[str, Any]]) -> int:
        now = _utc_now_iso()
        for c in chunks:
            vec = embed_text(f"{c['doc_title']} {c['section_ref']} {c['content']}")
            self._conn.execute(
                """
                INSERT INTO sqlrag_doc_chunks
                (id, workspace_id, chunk_id, account_id, doc_title, section_ref, content, embedding_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, chunk_id) DO UPDATE SET
                    content = excluded.content, embedding_json = excluded.embedding_json
                """,
                (
                    str(uuid.uuid4()),
                    workspace_id,
                    c["chunk_id"],
                    c.get("account_id"),
                    c["doc_title"],
                    c["section_ref"],
                    c["content"],
                    json.dumps(vec),
                    now,
                ),
            )
        self._conn.commit()
        return len(chunks)


class SupabaseStore:
    """Supabase PostgREST + pgvector HNSW persistence isolated by sqlrag_* tables and RLS secret."""

    backend_name = "supabase_pgvector"

    def __init__(self, supabase_url: str, anon_key: str, server_secret: str) -> None:
        self.base_url = supabase_url.rstrip("/")
        self.anon_key = anon_key.strip()
        self.server_secret = server_secret.strip()
        self._seeded = False
        self.used_fallback = False
        self._fallback = SQLiteStore(db_path=":memory:")

    @property
    def effective_backend(self) -> str:
        return "supabase_fallback_memory" if self.used_fallback else self.backend_name

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        hdrs = {
            "apikey": self.anon_key,
            "Authorization": f"Bearer {self.anon_key}",
            "x-sqlrag-server-secret": self.server_secret,
            "Content-Type": "application/json",
        }
        if extra:
            hdrs.update(extra)
        return hdrs

    def _ensure_demo_seed(self, client: httpx.Client) -> None:
        if self._seeded:
            return
        client.post(
            f"{self.base_url}/rest/v1/sqlrag_workspaces",
            headers=self._headers({"Prefer": "resolution=ignore-duplicates"}),
            json={"id": DEMO_WORKSPACE_ID, "session_key": DEMO_SESSION_KEY, "default_dialect": "postgresql"},
        )
        chk = client.get(
            f"{self.base_url}/rest/v1/sqlrag_accounts",
            headers=self._headers(),
            params={"workspace_id": f"eq.{DEMO_WORKSPACE_ID}", "select": "account_id", "limit": "1"},
        )
        if chk.status_code == 200 and len(chk.json()) > 0:
            self._seeded = True
            return

        client.post(
            f"{self.base_url}/rest/v1/sqlrag_accounts",
            headers=self._headers({"Prefer": "resolution=ignore-duplicates"}),
            json=[{**a, "workspace_id": DEMO_WORKSPACE_ID} for a in SEED_ACCOUNTS],
        )
        client.post(
            f"{self.base_url}/rest/v1/sqlrag_subscriptions",
            headers=self._headers({"Prefer": "resolution=ignore-duplicates"}),
            json=[{**s, "workspace_id": DEMO_WORKSPACE_ID} for s in SEED_SUBSCRIPTIONS],
        )
        client.post(
            f"{self.base_url}/rest/v1/sqlrag_invoices",
            headers=self._headers({"Prefer": "resolution=ignore-duplicates"}),
            json=[{**i, "workspace_id": DEMO_WORKSPACE_ID} for i in SEED_INVOICES],
        )
        client.post(
            f"{self.base_url}/rest/v1/sqlrag_incidents",
            headers=self._headers({"Prefer": "resolution=ignore-duplicates"}),
            json=[{**inc, "workspace_id": DEMO_WORKSPACE_ID} for inc in SEED_INCIDENTS],
        )
        chunk_rows = [
            {
                "workspace_id": DEMO_WORKSPACE_ID,
                "chunk_id": c["chunk_id"],
                "account_id": c["account_id"],
                "doc_title": c["doc_title"],
                "section_ref": c["section_ref"],
                "content": c["content"],
                "embedding": format_pgvector(embed_text(f"{c['doc_title']} {c['section_ref']} {c['content']}")),
            }
            for c in SEED_CHUNKS
        ]
        client.post(
            f"{self.base_url}/rest/v1/sqlrag_doc_chunks",
            headers=self._headers({"Prefer": "resolution=ignore-duplicates"}),
            json=chunk_rows,
        )
        self._seeded = True

    def ensure_workspace(self, session_key: str) -> str:
        clean = (session_key or DEMO_SESSION_KEY).strip()[:120] or DEMO_SESSION_KEY
        if clean == DEMO_SESSION_KEY:
            with httpx.Client(timeout=6.0) as client:
                self._ensure_demo_seed(client)
            return DEMO_WORKSPACE_ID

        ws_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"sqlrag:{clean}"))
        try:
            with httpx.Client(timeout=6.0) as client:
                self._ensure_demo_seed(client)
                client.post(
                    f"{self.base_url}/rest/v1/sqlrag_workspaces",
                    headers=self._headers({"Prefer": "resolution=ignore-duplicates"}),
                    json={"id": ws_id, "session_key": clean, "default_dialect": "postgresql"},
                )
            return ws_id
        except httpx.HTTPError:
            return self._fallback.ensure_workspace(clean)

    def execute_readonly_sql(self, logical_sql: str, workspace_id: str) -> tuple[list[str], list[dict[str, Any]], float]:
        t0 = time.perf_counter()
        self.used_fallback = False
        try:
            with httpx.Client(timeout=8.0) as client:
                self._ensure_demo_seed(client)
                resp = client.post(
                    f"{self.base_url}/rest/v1/rpc/exec_sqlrag_readonly",
                    headers=self._headers(),
                    json={
                        "query_text": logical_sql,
                        "p_workspace_id": workspace_id,
                        "p_demo_workspace_id": DEMO_WORKSPACE_ID,
                    },
                )
                resp.raise_for_status()
                rows = resp.json()
                if not isinstance(rows, list):
                    rows = []
                columns = list(rows[0].keys()) if rows else []
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                return columns, rows, elapsed_ms
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            logger.warning("Supabase execute_readonly_sql fallback (%s)", exc.__class__.__name__)
            self.used_fallback = True
            return self._fallback.execute_readonly_sql(logical_sql, workspace_id)

    def search_chunks(
        self,
        query_vec: list[float],
        account_ids: list[str] | None,
        top_k: int,
        include_global: bool,
        workspace_id: str,
    ) -> tuple[list[VectorChunkHit], float]:
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=8.0) as client:
                self._ensure_demo_seed(client)
                resp = client.post(
                    f"{self.base_url}/rest/v1/rpc/match_sqlrag_chunks",
                    headers=self._headers(),
                    json={
                        "query_embedding": format_pgvector(query_vec),
                        "account_ids": account_ids,
                        "match_count": top_k,
                        "include_global": include_global,
                        "p_workspace_id": workspace_id,
                        "p_demo_workspace_id": DEMO_WORKSPACE_ID,
                    },
                )
                resp.raise_for_status()
                raw_hits = resp.json() or []
                hits: list[VectorChunkHit] = []
                for row in raw_hits:
                    acct = row.get("account_id")
                    scope_type = (
                        "GLOBAL_FALLBACK"
                        if (account_ids is not None and len(account_ids) == 0 and acct is None)
                        else ("GLOBAL_POLICY" if acct is None else "ENTITY_SCOPED")
                    )
                    hits.append(
                        VectorChunkHit(
                            chunk_id=row["chunk_id"],
                            account_id=acct,
                            doc_title=row["doc_title"],
                            section_ref=row["section_ref"],
                            content=row["content"],
                            similarity=round(float(row["similarity"]), 4),
                            scope_type=scope_type,  # type: ignore[arg-type]
                        )
                    )
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                return hits, elapsed_ms
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            logger.warning("Supabase search_chunks fallback (%s)", exc.__class__.__name__)
            self.used_fallback = True
            return self._fallback.search_chunks(query_vec, account_ids, top_k, include_global, workspace_id)

    def consume_llm_quota(self, ip_hash: str) -> tuple[bool, int]:
        now = datetime.now(UTC)
        minute_bucket = f"{now:%Y%m%d%H}:{now.minute // 2:02d}"
        day_bucket = f"{now:%Y%m%d}"
        try:
            with httpx.Client(timeout=4.0) as client:
                burst = self._inc_bucket(client, f"ip:{ip_hash}", minute_bucket)
                daily_ip = self._inc_bucket(client, f"ipday:{ip_hash}", day_bucket)
                daily_global = self._inc_bucket(client, "global", day_bucket)
            allowed = burst <= 8 and daily_ip <= 35 and daily_global <= 150
            return allowed, max(0, 8 - burst)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return self._fallback.consume_llm_quota(ip_hash)

    def _inc_bucket(self, client: httpx.Client, scope_key: str, bucket: str) -> int:
        res = client.get(
            f"{self.base_url}/rest/v1/sqlrag_rate_limits",
            headers=self._headers(),
            params={"scope_key": f"eq.{scope_key}", "window_bucket": f"eq.{bucket}", "select": "id,hit_count"},
        )
        rows = res.json() if res.status_code == 200 else []
        if rows:
            next_val = int(rows[0]["hit_count"]) + 1
            client.patch(
                f"{self.base_url}/rest/v1/sqlrag_rate_limits",
                headers=self._headers(),
                params={"id": f"eq.{rows[0]['id']}"},
                json={"hit_count": next_val, "updated_at": _utc_now_iso()},
            )
            return next_val
        client.post(
            f"{self.base_url}/rest/v1/sqlrag_rate_limits",
            headers=self._headers({"Prefer": "resolution=ignore-duplicates"}),
            json={"scope_key": scope_key, "window_bucket": bucket, "hit_count": 1},
        )
        return 1

    def save_audit(self, workspace_id: str, entry: dict[str, Any]) -> None:
        try:
            with httpx.Client(timeout=5.0) as client:
                client.post(
                    f"{self.base_url}/rest/v1/sqlrag_audit_log",
                    headers=self._headers(),
                    json={
                        "workspace_id": workspace_id,
                        "request_id": entry["request_id"],
                        "question": entry["question"],
                        "dialect": entry["dialect"],
                        "route_mode": entry["route_mode"],
                        "decision": entry["decision"],
                        "block_code": entry.get("block_code"),
                        "logical_sql": entry.get("logical_sql"),
                        "postgres_sql": entry.get("postgres_sql"),
                        "mysql_sql": entry.get("mysql_sql"),
                        "sql_ms": entry.get("sql_ms", 0.0),
                        "vector_ms": entry.get("vector_ms", 0.0),
                        "matched_account_ids": entry.get("matched_account_ids", []),
                        "sql_row_count": entry.get("sql_row_count", 0),
                        "chunk_count": entry.get("chunk_count", 0),
                        "answer_summary": entry.get("answer_summary", "")[:600],
                    },
                )
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            self._fallback.save_audit(workspace_id, entry)

    def create_outbox_proposals(self, workspace_id: str, proposals: list[dict[str, Any]]) -> list[OutboxProposal]:
        created: list[OutboxProposal] = []
        try:
            with httpx.Client(timeout=5.0) as client:
                for prop in proposals:
                    chk = client.get(
                        f"{self.base_url}/rest/v1/sqlrag_outbox",
                        headers=self._headers(),
                        params={
                            "workspace_id": f"eq.{workspace_id}",
                            "account_id": f"eq.{prop['account_id']}",
                            "status": "eq.PENDING_APPROVAL",
                            "limit": "1",
                        },
                    )
                    existing = chk.json() if chk.status_code == 200 else []
                    if existing:
                        created.append(OutboxProposal(**existing[0]))
                        continue
                    ins = client.post(
                        f"{self.base_url}/rest/v1/sqlrag_outbox",
                        headers=self._headers({"Prefer": "return=representation"}),
                        json={
                            "workspace_id": workspace_id,
                            "account_id": prop["account_id"],
                            "account_name": prop["account_name"],
                            "credit_pct": prop["credit_pct"],
                            "credit_amount_eur": prop["credit_amount_eur"],
                            "sql_citation": prop["sql_citation"],
                            "contract_quote": prop["contract_quote"],
                            "status": "PENDING_APPROVAL",
                        },
                    )
                    if ins.status_code in (200, 201) and ins.json():
                        created.append(OutboxProposal(**ins.json()[0]))
            return created
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return self._fallback.create_outbox_proposals(workspace_id, proposals)

    def resolve_outbox(
        self, workspace_id: str, proposal_id: str, status: str, operator_note: str, webhook_status: str | None
    ) -> OutboxProposal | None:
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.patch(
                    f"{self.base_url}/rest/v1/sqlrag_outbox",
                    headers=self._headers({"Prefer": "return=representation"}),
                    params={"id": f"eq.{proposal_id}", "workspace_id": f"eq.{workspace_id}"},
                    json={
                        "status": status,
                        "operator_note": operator_note,
                        "webhook_status": webhook_status,
                        "resolved_at": _utc_now_iso(),
                    },
                )
                if resp.status_code == 200 and resp.json():
                    return OutboxProposal(**resp.json()[0])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            logger.warning("Supabase resolve_outbox fallback (%s)", exc.__class__.__name__)
        return self._fallback.resolve_outbox(workspace_id, proposal_id, status, operator_note, webhook_status)

    def get_history(self, workspace_id: str) -> tuple[list[dict[str, Any]], list[OutboxProposal]]:
        ws_filter = f"in.({DEMO_WORKSPACE_ID},{workspace_id})"
        try:
            with httpx.Client(timeout=6.0) as client:
                self._ensure_demo_seed(client)
                aud_res = client.get(
                    f"{self.base_url}/rest/v1/sqlrag_audit_log",
                    headers=self._headers(),
                    params={"workspace_id": ws_filter, "order": "created_at.desc", "limit": "60"},
                )
                out_res = client.get(
                    f"{self.base_url}/rest/v1/sqlrag_outbox",
                    headers=self._headers(),
                    params={"workspace_id": ws_filter, "order": "created_at.desc", "limit": "40"},
                )
                audits = aud_res.json() if aud_res.status_code == 200 else []
                outbox = [OutboxProposal(**row) for row in (out_res.json() if out_res.status_code == 200 else [])]
                return audits, outbox
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return self._fallback.get_history(workspace_id)

    def get_schema_summary(self, workspace_id: str) -> dict[str, Any]:
        ws_filter = f"in.({DEMO_WORKSPACE_ID},{workspace_id})"
        try:
            with httpx.Client(timeout=6.0) as client:
                self._ensure_demo_seed(client)
                counts: dict[str, int] = {}
                for tbl in ("accounts", "subscriptions", "invoices", "incidents", "doc_chunks"):
                    r = client.get(
                        f"{self.base_url}/rest/v1/sqlrag_{tbl}",
                        headers=self._headers({"Prefer": "count=exact"}),
                        params={"workspace_id": ws_filter, "select": "id", "limit": "1"},
                    )
                    cr = r.headers.get("content-range", "0/0")
                    counts[tbl] = int(cr.split("/")[-1]) if "/" in cr and cr.split("/")[-1].isdigit() else 0

                acct_res = client.get(
                    f"{self.base_url}/rest/v1/sqlrag_accounts",
                    headers=self._headers(),
                    params={
                        "workspace_id": ws_filter,
                        "select": "account_id,name,country,segment,arr_eur,sla_tier,status",
                        "order": "arr_eur.desc",
                        "limit": "8",
                    },
                )
                chunk_res = client.get(
                    f"{self.base_url}/rest/v1/sqlrag_doc_chunks",
                    headers=self._headers(),
                    params={
                        "workspace_id": ws_filter,
                        "select": "chunk_id,account_id,doc_title,section_ref,content",
                        "order": "created_at.desc",
                        "limit": "8",
                    },
                )
                return {
                    "tables": {k: sorted(v) for k, v in ALLOWED_TABLES.items()},
                    "counts": counts,
                    "vector_index": {"engine": "pgvector-hnsw", "dimensions": 384, "metric": "cosine (<=>)"},
                    "sample_accounts": acct_res.json() if acct_res.status_code == 200 else [],
                    "sample_chunks": chunk_res.json() if chunk_res.status_code == 200 else [],
                }
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return self._fallback.get_schema_summary(workspace_id)

    def ingest_accounts(self, workspace_id: str, rows: list[dict[str, Any]]) -> int:
        payload = [{**r, "workspace_id": workspace_id, "arr_eur": float(r["arr_eur"])} for r in rows]
        with httpx.Client(timeout=8.0) as client:
            res = client.post(
                f"{self.base_url}/rest/v1/sqlrag_accounts",
                headers=self._headers({"Prefer": "resolution=merge-duplicates"}),
                params={"on_conflict": "workspace_id,account_id"},
                json=payload,
            )
            res.raise_for_status()
        return len(payload)

    def ingest_incidents(self, workspace_id: str, rows: list[dict[str, Any]]) -> int:
        payload = [
            {
                **r,
                "workspace_id": workspace_id,
                "downtime_minutes": int(r["downtime_minutes"]),
                "resolved": str(r.get("resolved", "true")).lower() in ("1", "true", "yes"),
            }
            for r in rows
        ]
        with httpx.Client(timeout=8.0) as client:
            res = client.post(
                f"{self.base_url}/rest/v1/sqlrag_incidents",
                headers=self._headers({"Prefer": "resolution=merge-duplicates"}),
                params={"on_conflict": "workspace_id,incident_id"},
                json=payload,
            )
            res.raise_for_status()
        return len(payload)

    def ingest_invoices(self, workspace_id: str, rows: list[dict[str, Any]]) -> int:
        payload = [{**r, "workspace_id": workspace_id, "amount_eur": float(r["amount_eur"])} for r in rows]
        with httpx.Client(timeout=8.0) as client:
            res = client.post(
                f"{self.base_url}/rest/v1/sqlrag_invoices",
                headers=self._headers({"Prefer": "resolution=merge-duplicates"}),
                params={"on_conflict": "workspace_id,invoice_id"},
                json=payload,
            )
            res.raise_for_status()
        return len(payload)

    def ingest_chunks(self, workspace_id: str, chunks: list[dict[str, Any]]) -> int:
        payload = [
            {
                "workspace_id": workspace_id,
                "chunk_id": c["chunk_id"],
                "account_id": c.get("account_id"),
                "doc_title": c["doc_title"],
                "section_ref": c["section_ref"],
                "content": c["content"],
                "embedding": format_pgvector(embed_text(f"{c['doc_title']} {c['section_ref']} {c['content']}")),
            }
            for c in chunks
        ]
        with httpx.Client(timeout=8.0) as client:
            res = client.post(
                f"{self.base_url}/rest/v1/sqlrag_doc_chunks",
                headers=self._headers({"Prefer": "resolution=merge-duplicates"}),
                params={"on_conflict": "workspace_id,chunk_id"},
                json=payload,
            )
            res.raise_for_status()
        return len(payload)


def hash_ip(raw_ip: str) -> str:
    salt = os.getenv("SQLRAG_IP_SALT", "sqlrag-default-salt")
    return hashlib.sha256(f"{salt}:{raw_ip}".encode()).hexdigest()[:24]


def create_store() -> SQLiteStore | SupabaseStore:
    mode = os.getenv("SQLRAG_STORAGE_MODE", "sqlite").strip().lower()
    supabase_url = os.getenv("SUPABASE_URL", "").strip()
    anon_key = os.getenv("SUPABASE_ANON_KEY", "").strip()
    server_secret = os.getenv("SQLRAG_SERVER_SECRET", "").strip()

    if mode == "supabase" and supabase_url and anon_key and server_secret:
        return SupabaseStore(supabase_url=supabase_url, anon_key=anon_key, server_secret=server_secret)
    return SQLiteStore()
