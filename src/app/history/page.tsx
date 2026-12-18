"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowCounterClockwise,
  CheckCircle,
  CircleNotch,
  DownloadSimple,
  Printer,
  ShieldCheck,
  ShieldWarning,
  XCircle,
} from "@phosphor-icons/react";
import { getOrCreateSessionKey, type AuditLogRow, type OutboxProposal } from "@/lib/types";

type AuditFilter = "ALL" | "ALLOWED" | "BLOCKED" | "HYBRID";

export default function HistoryPage() {
  const [audits, setAudits] = useState<AuditLogRow[]>([]);
  const [outbox, setOutbox] = useState<OutboxProposal[]>([]);
  const [backend, setBackend] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [sessionKey, setSessionKey] = useState("demo-default");
  const [filter, setFilter] = useState<AuditFilter>("ALL");
  const [searchTerm, setSearchTerm] = useState("");
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const [outboxToast, setOutboxToast] = useState<string | null>(null);

  const loadHistory = useCallback(async () => {
    setLoading(true);
    const key = getOrCreateSessionKey();
    setSessionKey(key);
    try {
      const res = await fetch(`/api/history?session_key=${encodeURIComponent(key)}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setAudits(data.audits || []);
      setOutbox(data.outbox || []);
      setBackend(data.storage_backend || "");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  async function handleResolveOutbox(proposalId: string, action: "approve" | "reject") {
    setResolvingId(proposalId);
    setOutboxToast(null);
    try {
      const res = await fetch(`/api/outbox/${proposalId}/resolve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_key: sessionKey,
          action,
          operator_note:
            action === "approve"
              ? "Approved from Audit Ledger queue."
              : "Rejected from Audit Ledger queue.",
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data?.detail || "Unable to update proposal.");
      }
      const updated = data.proposal as OutboxProposal;
      setOutbox((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      setOutboxToast(`Updated ${updated.account_name} to ${updated.status}.`);
    } catch (err) {
      setOutboxToast(err instanceof Error ? err.message : "Approval action failed.");
    } finally {
      setResolvingId(null);
    }
  }

  const blockedCount = audits.filter((a) => a.decision !== "ALLOWED" && a.decision !== "SKIPPED").length;

  const filteredAudits = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return audits.filter((row) => {
      const isBlocked = row.decision !== "ALLOWED" && row.decision !== "SKIPPED";
      if (filter === "ALLOWED" && isBlocked) return false;
      if (filter === "BLOCKED" && !isBlocked) return false;
      if (filter === "HYBRID" && row.route_mode !== "HYBRID_SQL_PLUS_RAG") return false;
      if (q) {
        const hay = `${row.question} ${row.logical_sql || ""} ${row.decision} ${row.route_mode}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [audits, filter, searchTerm]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#0F172A] sm:text-2xl">
            Query Audit Ledger &amp; Safety Blocks
          </h1>
          <p className="mt-1 text-sm text-[#334155]">
            Chronological log of AST-verified queries, blocked SQL mutations, latency splits, and SLA credit approvals.
          </p>
        </div>

        <div className="no-print flex flex-wrap items-center gap-2">
          <a
            href={`/api/audit/export?session_key=${encodeURIComponent(sessionKey)}`}
            className="no-wrap-ctrl inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-[#CBD5E1] bg-white px-3 py-2 text-xs font-semibold text-[#0F172A] transition-colors hover:bg-[#F1F5F9]"
          >
            <DownloadSimple size={15} weight="bold" aria-hidden="true" />
            <span>Export CSV</span>
          </a>
          <button
            type="button"
            onClick={() => window.print()}
            className="no-wrap-ctrl inline-flex cursor-pointer items-center gap-1.5 rounded-md bg-[#0F172A] px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#1E293B]"
          >
            <Printer size={15} weight="bold" aria-hidden="true" />
            <span>Print A4 Brief</span>
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 font-mono text-xs text-[#334155] tabular-nums">
          <span className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1">
            Logged Queries: {audits.length}
          </span>
          <span className="rounded border border-[#FCA5A5] bg-[#FEF2F2] px-2.5 py-1 text-[#B91C1C]">
            Blocked Attacks: {blockedCount}
          </span>
          <span className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1">
            Outbox Proposals: {outbox.length}
          </span>
          {backend && (
            <span className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1">
              Store: {backend}
            </span>
          )}
        </div>

        <div className="no-print flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Filter audit entries" className="inline-flex rounded-md border border-[#CBD5E1] bg-white p-0.5">
            {(["ALL", "ALLOWED", "BLOCKED", "HYBRID"] as const).map((item) => (
              <button
                key={item}
                type="button"
                onClick={() => setFilter(item)}
                aria-pressed={filter === item}
                className={`no-wrap-ctrl cursor-pointer rounded px-2.5 py-1 text-xs font-semibold transition-colors ${
                  filter === item ? "bg-[#2563EB] text-white" : "text-[#334155] hover:text-[#0F172A]"
                }`}
              >
                {item === "ALL" ? "All" : item === "ALLOWED" ? "Allowed" : item === "BLOCKED" ? "Blocked" : "Hybrid"}
              </button>
            ))}
          </div>
          <div>
            <label htmlFor="history-search" className="sr-only">
              Search audit questions or SQL
            </label>
            <input
              id="history-search"
              type="search"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Filter question or SQL..."
              className="rounded-md border border-[#64748B] bg-white px-3 py-1.5 text-xs text-[#0F172A] placeholder:text-[#475569] focus:border-[#2563EB] focus:outline-none"
            />
          </div>
        </div>
      </div>

      {loading ? (
        <div className="flex items-center gap-2 rounded-lg border border-[#CBD5E1] bg-white p-6 text-sm text-[#334155]">
          <CircleNotch size={18} className="animate-spin" aria-hidden="true" />
          <span>Loading audit ledger...</span>
        </div>
      ) : (
        <>
          <section className="relative overflow-hidden rounded-lg border border-[#CBD5E1] bg-white shadow-sm">
            <div className="border-b border-[#CBD5E1] bg-[#F8FAFC] px-4 py-3">
              <h2 className="text-sm font-semibold text-[#0F172A]">
                SQL &amp; pgvector Execution History ({filteredAudits.length})
              </h2>
            </div>

            {filteredAudits.length === 0 ? (
              <div className="p-6 text-sm text-[#334155]">
                No audit entries match the current filter. Run a query on the Workbench to record one.
              </div>
            ) : (
              <div tabIndex={0} aria-label="Query audit history table" className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead className="border-b border-[#CBD5E1] bg-[#F8FAFC] font-mono text-[#0F172A]">
                    <tr>
                      <th scope="col" className="whitespace-nowrap px-3.5 py-2.5 font-semibold">
                        Decision
                      </th>
                      <th scope="col" className="whitespace-nowrap px-3.5 py-2.5 font-semibold">
                        Route
                      </th>
                      <th scope="col" className="whitespace-nowrap px-3.5 py-2.5 font-semibold">
                        Dialect
                      </th>
                      <th scope="col" className="whitespace-nowrap px-3.5 py-2.5 font-semibold">
                        Latency
                      </th>
                      <th scope="col" className="whitespace-nowrap px-3.5 py-2.5 font-semibold">
                        Scope IDs
                      </th>
                      <th scope="col" className="px-3.5 py-2.5 font-semibold">
                        Question &amp; SQL
                      </th>
                      <th scope="col" className="no-print whitespace-nowrap px-3.5 py-2.5 font-semibold">
                        Action
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E2E8F0]">
                    {filteredAudits.map((row) => {
                      const blocked = row.decision !== "ALLOWED" && row.decision !== "SKIPPED";
                      return (
                        <tr key={row.id || row.request_id} className="print-break-inside-avoid align-top">
                          <td className="whitespace-nowrap px-3.5 py-3">
                            <span
                              className={`no-wrap-ctrl inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono text-[11px] font-semibold ${
                                blocked
                                  ? "bg-[#FEE2E2] text-[#991B1B]"
                                  : row.decision === "SKIPPED"
                                    ? "bg-[#F1F5F9] text-[#334155]"
                                    : "bg-[#CCFBF1] text-[#115E59]"
                              }`}
                            >
                              {blocked ? (
                                <ShieldWarning size={12} weight="bold" aria-hidden="true" />
                              ) : (
                                <ShieldCheck size={12} weight="bold" aria-hidden="true" />
                              )}
                              <span>{row.decision}</span>
                            </span>
                          </td>
                          <td className="whitespace-nowrap px-3.5 py-3 font-mono text-[#0F172A]">
                            {row.route_mode}
                          </td>
                          <td className="whitespace-nowrap px-3.5 py-3 font-mono text-[#334155]">
                            {row.dialect}
                          </td>
                          <td className="whitespace-nowrap px-3.5 py-3 font-mono text-[#0F172A] tabular-nums">
                            SQL {Number(row.sql_ms || 0).toFixed(1)}ms / Vec {Number(row.vector_ms || 0).toFixed(1)}ms
                          </td>
                          <td className="whitespace-nowrap px-3.5 py-3 font-mono text-[#1D4ED8]">
                            {(row.matched_account_ids || []).join(", ") || "None"}
                          </td>
                          <td className="min-w-[260px] px-3.5 py-3">
                            <p className="font-medium text-[#0F172A]">{row.question}</p>
                            {row.logical_sql && (
                              <pre
                                tabIndex={0}
                                aria-label="Logged SQL query"
                                className="mt-1.5 overflow-x-auto rounded bg-[#0B1120] p-2 font-mono text-[11px] text-[#E2E8F0]"
                              >
                                <code>{row.logical_sql}</code>
                              </pre>
                            )}
                          </td>
                          <td className="no-print whitespace-nowrap px-3.5 py-3">
                            <Link
                              href={`/?q=${encodeURIComponent(row.question)}&dialect=${row.dialect}`}
                              className="no-wrap-ctrl relative inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs font-medium text-[#0F172A] transition-colors hover:border-[#2563EB] hover:text-[#1D4ED8]"
                            >
                              <ArrowCounterClockwise size={13} aria-hidden="true" />
                              <span>
                                Re-run<span className="sr-only"> query {row.request_id}</span>
                              </span>
                            </Link>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {outbox.length > 0 && (
            <section className="relative overflow-hidden rounded-lg border border-[#CBD5E1] bg-white shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#CBD5E1] bg-[#F8FAFC] px-4 py-3">
                <h2 className="text-sm font-semibold text-[#0F172A]">Finance &amp; Ops Outbox Decisions</h2>
                {outboxToast && (
                  <span role="status" className="font-mono text-xs font-medium text-[#0F766E]">
                    {outboxToast}
                  </span>
                )}
              </div>
              <div tabIndex={0} aria-label="Outbox approval decisions table" className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead className="border-b border-[#CBD5E1] bg-[#F8FAFC] font-mono text-[#0F172A]">
                    <tr>
                      <th scope="col" className="whitespace-nowrap px-3.5 py-2.5 font-semibold">
                        Account
                      </th>
                      <th scope="col" className="whitespace-nowrap px-3.5 py-2.5 font-semibold">
                        Credit
                      </th>
                      <th scope="col" className="whitespace-nowrap px-3.5 py-2.5 font-semibold">
                        Status
                      </th>
                      <th scope="col" className="px-3.5 py-2.5 font-semibold">
                        Citation &amp; Contract Clause
                      </th>
                      <th scope="col" className="no-print whitespace-nowrap px-3.5 py-2.5 font-semibold">
                        Human Gate
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E2E8F0]">
                    {outbox.map((item) => {
                      const isPending = item.status === "PENDING_APPROVAL";
                      const busy = resolvingId === item.id;
                      return (
                        <tr key={item.id} className="align-top">
                          <td className="whitespace-nowrap px-3.5 py-3 font-medium text-[#0F172A]">
                            {item.account_name}{" "}
                            <span className="font-mono text-[#1D4ED8]">({item.account_id})</span>
                          </td>
                          <td className="whitespace-nowrap px-3.5 py-3 font-mono font-semibold text-[#0F766E] tabular-nums">
                            {item.credit_pct}% (EUR {item.credit_amount_eur.toLocaleString("en-US", { minimumFractionDigits: 2 })})
                          </td>
                          <td className="whitespace-nowrap px-3.5 py-3 font-mono font-semibold text-[#0F172A]">
                            {item.status}
                          </td>
                          <td className="px-3.5 py-3 text-[#334155]">
                            <p className="font-mono text-[11px] text-[#475569]">{item.sql_citation}</p>
                            <p className="mt-1">{item.contract_quote}</p>
                          </td>
                          <td className="no-print whitespace-nowrap px-3.5 py-3">
                            {isPending ? (
                              <div className="flex items-center gap-1.5">
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => void handleResolveOutbox(item.id, "approve")}
                                  className="no-wrap-ctrl relative inline-flex cursor-pointer items-center gap-1 rounded bg-[#0F766E] px-2.5 py-1 text-xs font-semibold text-white transition-colors hover:bg-[#115E59] disabled:opacity-50"
                                >
                                  <CheckCircle size={13} weight="bold" aria-hidden="true" />
                                  <span>
                                    Approve<span className="sr-only"> credit memo for {item.account_name}</span>
                                  </span>
                                </button>
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => void handleResolveOutbox(item.id, "reject")}
                                  className="no-wrap-ctrl relative inline-flex cursor-pointer items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs font-medium text-[#334155] transition-colors hover:bg-[#FEF2F2] hover:text-[#B91C1C] disabled:opacity-50"
                                >
                                  <XCircle size={13} aria-hidden="true" />
                                  <span>
                                    Reject<span className="sr-only"> credit memo for {item.account_name}</span>
                                  </span>
                                </button>
                              </div>
                            ) : (
                              <span className="font-mono text-[11px] text-[#475569]">Resolved</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
