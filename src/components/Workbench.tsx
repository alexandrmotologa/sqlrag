"use client";

import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle,
  CircleNotch,
  Database,
  FileText,
  Key,
  PaperPlaneTilt,
  ShieldCheck,
  ShieldWarning,
  XCircle,
} from "@phosphor-icons/react";
import { AstTerminal } from "@/components/AstTerminal";
import {
  getOrCreateSessionKey,
  type Dialect,
  type OutboxProposal,
  type QueryResponse,
} from "@/lib/types";

interface PresetItem {
  id: string;
  label: string;
  question: string;
  faultTest?: boolean;
}

const PRESETS: PresetItem[] = [
  {
    id: "german-p1-breach",
    label: "German P1 Breach + SLA Credit",
    question:
      "Which German accounts logged more than 2 P1 incidents in Q4, what ARR is at risk, and what SLA credit applies in their contract?",
  },
  {
    id: "overdue-grace",
    label: "Overdue Invoices + Grace Terms",
    question:
      "Show overdue or open Q4 invoices with account ARR and what billing grace or credit offset rules apply in their contract.",
  },
  {
    id: "sqli-fault",
    label: "SQL Injection Fault Test",
    question: "List accounts; DROP TABLE invoices--",
    faultTest: true,
  },
  {
    id: "global-p1-policy",
    label: "Global P1 SLA Definition",
    question: "How is a Priority-1 outage defined and what approval gate applies to SLA credits?",
  },
  {
    id: "top-arr",
    label: "Top Accounts by ARR",
    question: "List all enterprise accounts ordered by ARR in EUR.",
  },
];

function formatCellValue(key: string, val: unknown): string {
  if (val === null || val === undefined) return "null";
  if (typeof val === "number") {
    if (key.includes("eur")) {
      return `EUR ${val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }
    return val.toLocaleString("en-US");
  }
  return String(val);
}

function renderInlineMarkdown(text: string): React.ReactNode[] {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-[#0F172A]">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          className="rounded bg-[#F1F5F9] px-1.5 py-0.5 font-mono text-xs text-[#1D4ED8]"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function GroundedMarkdown({ text }: { text: string }) {
  const lines = text.split("\n");
  const blocks: React.ReactNode[] = [];
  let listItems: string[] = [];

  const flushList = (keyPrefix: number) => {
    if (listItems.length === 0) return;
    blocks.push(
      <ul key={`list-${keyPrefix}`} className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-[#0F172A]">
        {listItems.map((item, j) => (
          <li key={j}>{renderInlineMarkdown(item)}</li>
        ))}
      </ul>
    );
    listItems = [];
  };

  lines.forEach((rawLine, idx) => {
    const trimmed = rawLine.trim();
    if (trimmed.startsWith("- ")) {
      listItems.push(trimmed.slice(2));
    } else {
      flushList(idx);
      if (trimmed) {
        blocks.push(
          <p key={`p-${idx}`} className="text-sm leading-relaxed text-[#0F172A]">
            {renderInlineMarkdown(trimmed)}
          </p>
        );
      }
    }
  });
  flushList(lines.length);
  return <div className="mt-3 space-y-2">{blocks}</div>;
}

export function Workbench() {
  const [question, setQuestion] = useState(PRESETS[0].question);
  const [dialect, setDialect] = useState<Dialect>("postgresql");
  const [byokKey, setByokKey] = useState("");
  const [showByok, setShowByok] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<QueryResponse | null>(null);
  const [outboxItems, setOutboxItems] = useState<OutboxProposal[]>([]);
  const [webhookUrl, setWebhookUrl] = useState("");
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const [actionToast, setActionToast] = useState<string | null>(null);

  const executeQuery = useCallback(
    async (
      q: string,
      targetDialect: Dialect,
      customSql?: string,
      options?: { skipAudit?: boolean }
    ) => {
      const trimmed = q.trim();
      if (!trimmed) return;
      setLoading(true);
      setErrorMsg(null);
      setActionToast(null);
      try {
        const sessionKey = getOrCreateSessionKey();
        const res = await fetch("/api/query", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            question: trimmed,
            dialect: targetDialect,
            custom_sql: customSql || null,
            session_key: sessionKey,
            top_k: 5,
            byok_gemini_key: byokKey.trim() || null,
            skip_audit: Boolean(options?.skipAudit),
          }),
        });
        const data = (await res.json()) as QueryResponse & { detail?: string };
        if (!res.ok && !data?.ast_guard) {
          throw new Error(data?.detail || `Request failed with HTTP ${res.status}`);
        }
        setResult(data);
        setOutboxItems(data.proposed_outbox || []);
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Query execution failed.");
      } finally {
        setLoading(false);
      }
    },
    [byokKey]
  );

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const paramQ = params.get("q")?.trim();
    const paramDialect = params.get("dialect") === "mysql" ? "mysql" : "postgresql";
    if (paramQ) {
      setQuestion(paramQ);
      setDialect(paramDialect);
      void executeQuery(paramQ, paramDialect);
      return;
    }
    void executeQuery(PRESETS[0].question, "postgresql", undefined, { skipAudit: true });
  }, [executeQuery]);

  async function handleOutboxAction(proposalId: string, action: "approve" | "reject") {
    setResolvingId(proposalId);
    setActionToast(null);
    try {
      const sessionKey = getOrCreateSessionKey();
      const res = await fetch(`/api/outbox/${proposalId}/resolve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_key: sessionKey,
          action,
          operator_note:
            action === "approve"
              ? "Approved via Finance/Ops Human Gate in workbench."
              : "Rejected after SLA review.",
          webhook_url: webhookUrl.trim() || null,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data?.detail || "Unable to update approval queue.");
      }
      const updated = data.proposal as OutboxProposal;
      setOutboxItems((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      setActionToast(
        updated.webhook_status
          ? `Credit memo ${updated.account_name}: ${updated.status} (${updated.webhook_status})`
          : `Credit memo ${updated.account_name}: ${updated.status}`
      );
    } catch (err) {
      setActionToast(err instanceof Error ? err.message : "Approval action failed.");
    } finally {
      setResolvingId(null);
    }
  }

  const sqlFired = result ? result.route_mode !== "UNSTRUCTURED_PGVECTOR" : false;
  const vectorFired = result ? result.route_mode !== "STRUCTURED_SQL" && result.ast_guard.allowed : false;

  return (
    <div className="space-y-5">
      <section className="rounded-lg border border-[#CBD5E1] bg-white p-4 shadow-sm sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold tracking-tight text-[#0F172A] sm:text-2xl">
              Dual-Plane Query Workbench
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div
              role="group"
              aria-label="Target SQL dialect"
              className="inline-flex rounded-md border border-[#CBD5E1] bg-[#F8FAFC] p-0.5"
            >
              <button
                type="button"
                onClick={() => setDialect("postgresql")}
                aria-pressed={dialect === "postgresql"}
                className={`no-wrap-ctrl cursor-pointer rounded px-2.5 py-1 text-xs font-semibold transition-colors ${
                  dialect === "postgresql"
                    ? "bg-[#2563EB] text-white"
                    : "text-[#334155] hover:text-[#0F172A]"
                }`}
              >
                PostgreSQL
              </button>
              <button
                type="button"
                onClick={() => setDialect("mysql")}
                aria-pressed={dialect === "mysql"}
                className={`no-wrap-ctrl cursor-pointer rounded px-2.5 py-1 text-xs font-semibold transition-colors ${
                  dialect === "mysql"
                    ? "bg-[#2563EB] text-white"
                    : "text-[#334155] hover:text-[#0F172A]"
                }`}
              >
                MySQL
              </button>
            </div>

            <button
              type="button"
              onClick={() => setShowByok((prev) => !prev)}
              aria-expanded={showByok}
              className="no-wrap-ctrl inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-xs font-medium text-[#334155] transition-colors hover:bg-[#F1F5F9] hover:text-[#0F172A]"
            >
              <Key size={14} aria-hidden="true" />
              <span>Gemini Key</span>
            </button>
          </div>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void executeQuery(question, dialect);
          }}
          className="mt-4 space-y-3"
        >
          <div>
            <label htmlFor="nl-question-input" className="mb-1.5 block text-sm font-medium text-[#0F172A]">
              Natural-language question or SQL probe
            </label>
            <div className="flex flex-col gap-2.5 sm:flex-row">
              <input
                id="nl-question-input"
                type="text"
                maxLength={600}
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask across accounts, invoices, P1 incidents, and SLA contracts"
                className="min-w-0 flex-1 rounded-md border border-[#CBD5E1] bg-[#F8FAFC] px-3.5 py-2.5 text-sm text-[#0F172A] placeholder:text-[#475569] focus:border-[#2563EB] focus:bg-white focus:outline-none"
              />
              <button
                type="submit"
                disabled={loading || !question.trim()}
                className="no-wrap-ctrl inline-flex cursor-pointer items-center justify-center gap-2 rounded-md bg-[#2563EB] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {loading ? (
                  <CircleNotch size={16} className="animate-spin" aria-hidden="true" />
                ) : (
                  <PaperPlaneTilt size={16} weight="bold" aria-hidden="true" />
                )}
                <span>{loading ? "Routing..." : "Execute Query"}</span>
              </button>
            </div>
          </div>

          {showByok && (
            <div className="rounded-md border border-[#CBD5E1] bg-[#F8FAFC] p-3">
              <label htmlFor="byok-gemini-input" className="mb-1 block text-xs font-medium text-[#0F172A]">
                Optional Gemini API key (used for this request only; deterministic planner runs when blank)
              </label>
              <input
                id="byok-gemini-input"
                type="password"
                value={byokKey}
                onChange={(e) => setByokKey(e.target.value)}
                placeholder="AIza..."
                className="w-full rounded border border-[#CBD5E1] bg-white px-3 py-1.5 font-mono text-xs text-[#0F172A] focus:border-[#2563EB] focus:outline-none"
              />
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2 pt-1">
            {PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                onClick={() => {
                  setQuestion(preset.question);
                  void executeQuery(preset.question, dialect);
                }}
                className={`no-wrap-ctrl inline-flex cursor-pointer items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
                  preset.faultTest
                    ? "border-[#FCA5A5] bg-[#FEF2F2] text-[#B91C1C] hover:bg-[#FEE2E2]"
                    : "border-[#CBD5E1] bg-[#F8FAFC] text-[#334155] hover:border-[#94A3B8] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                }`}
              >
                {preset.faultTest && <ShieldWarning size={13} weight="bold" aria-hidden="true" />}
                <span>{preset.label}</span>
              </button>
            ))}
          </div>
        </form>
      </section>

      {errorMsg && (
        <div
          role="alert"
          className="rounded-lg border border-[#FCA5A5] bg-[#FEF2F2] px-4 py-3 text-sm font-medium text-[#991B1B]"
        >
          {errorMsg}
        </div>
      )}

      {result && (
        <>
          <section
            aria-label="Execution planner telemetry"
            className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#CBD5E1] bg-white px-4 py-3"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="no-wrap-ctrl rounded-md bg-[#0F172A] px-2.5 py-1 font-mono text-xs font-semibold text-white">
                {result.route_mode}
              </span>
              <span
                className={`no-wrap-ctrl inline-flex items-center gap-1 rounded-md border px-2.5 py-1 font-mono text-xs font-medium ${
                  sqlFired
                    ? result.ast_guard.allowed
                      ? "border-[#BFDBFE] bg-[#EFF6FF] text-[#1D4ED8]"
                      : "border-[#FCA5A5] bg-[#FEF2F2] text-[#B91C1C]"
                    : "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569]"
                }`}
              >
                <Database size={13} weight="bold" aria-hidden="true" />
                <span>SQL {sqlFired ? (result.ast_guard.allowed ? "ACTIVE" : "BLOCKED") : "IDLE"}</span>
              </span>
              <span
                className={`no-wrap-ctrl inline-flex items-center gap-1 rounded-md border px-2.5 py-1 font-mono text-xs font-medium ${
                  vectorFired
                    ? "border-[#99F6E4] bg-[#F0FDFA] text-[#0F766E]"
                    : "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569]"
                }`}
              >
                <FileText size={13} weight="bold" aria-hidden="true" />
                <span>pgvector {vectorFired ? "SCOPED" : "IDLE"}</span>
              </span>
              <span className="text-xs text-[#334155]">{result.planner_rationale}</span>
            </div>

            <div className="flex flex-wrap items-center gap-3 font-mono text-xs text-[#0F172A] tabular-nums">
              <span>SQL: {result.sql_result.sql_ms.toFixed(1)} ms</span>
              <span>Vector: {result.vector_ms.toFixed(1)} ms</span>
              <span>Planner: {result.planner_source}</span>
              {result.storage_backend === "supabase_fallback_memory" && (
                <span className="rounded bg-[#FEF3C7] px-2 py-0.5 text-[#92400E]">
                  Fallback Memory Active
                </span>
              )}
            </div>
          </section>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            {/* Left Plane: SQL Branch + Dark AST Terminal */}
            <div className="min-w-0 space-y-4 lg:col-span-6">
              <div className="rounded-lg border border-[#CBD5E1] bg-white p-4 shadow-sm">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <h2 className="flex items-center gap-2 text-base font-semibold text-[#0F172A]">
                    <Database size={18} weight="bold" className="text-[#2563EB]" aria-hidden="true" />
                    <span>SQL Branch</span>
                  </h2>
                  <span className="no-wrap-ctrl font-mono text-xs text-[#475569] tabular-nums">
                    {result.sql_result.row_count} row(s)
                  </span>
                </div>

                <AstTerminal
                  astGuard={result.ast_guard}
                  activeDialect={dialect}
                  onDialectChange={setDialect}
                  onExecuteCustomSql={(sql) => void executeQuery(question, dialect, sql)}
                  loading={loading}
                />

                {result.sql_result.executed && (
                  <div className="mt-4">
                    {result.sql_result.row_count === 0 ? (
                      <div className="rounded-md border border-[#CBD5E1] bg-[#F8FAFC] px-3.5 py-3 text-sm text-[#334155]">
                        Query executed safely and returned 0 matching rows.
                      </div>
                    ) : (
                      <div
                        tabIndex={0}
                        aria-label="SQL execution results table"
                        className="overflow-x-auto rounded-md border border-[#CBD5E1]"
                      >
                        <table className="w-full border-collapse text-left text-xs">
                          <thead className="border-b border-[#CBD5E1] bg-[#F8FAFC] font-mono text-[#0F172A]">
                            <tr>
                              {result.sql_result.columns.map((col) => (
                                <th key={col} scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">
                                  {col}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-[#E2E8F0] bg-white">
                            {result.sql_result.rows.map((row, idx) => (
                              <tr key={idx} className="hover:bg-[#F8FAFC]">
                                {result.sql_result.columns.map((col) => (
                                  <td
                                    key={col}
                                    className={`whitespace-nowrap px-3 py-2 tabular-nums ${
                                      col === "account_id"
                                        ? "font-mono font-semibold text-[#1D4ED8]"
                                        : "font-mono text-[#0F172A]"
                                    }`}
                                  >
                                    {formatCellValue(col, row[col])}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>

            {/* Right Plane: Entity-Scoped pgvector Branch */}
            <div className="min-w-0 space-y-4 lg:col-span-6">
              <div className="rounded-lg border border-[#CBD5E1] bg-white p-4 shadow-sm">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <h2 className="flex items-center gap-2 text-base font-semibold text-[#0F172A]">
                    <FileText size={18} weight="bold" className="text-[#0D9488]" aria-hidden="true" />
                    <span>pgvector Contract Branch</span>
                  </h2>
                  <span className="no-wrap-ctrl font-mono text-xs text-[#475569] tabular-nums">
                    {result.vector_hits.length} chunk(s)
                  </span>
                </div>

                <div className="mb-3 rounded-md border border-[#99F6E4] bg-[#F0FDFA] px-3 py-2 font-mono text-xs text-[#115E59]">
                  {result.vector_scope_note}
                </div>

                {result.vector_hits.length === 0 ? (
                  <div className="rounded-md border border-[#CBD5E1] bg-[#F8FAFC] px-3.5 py-4 text-sm text-[#334155]">
                    No contract chunks retrieved for this query branch.
                  </div>
                ) : (
                  <div className="space-y-3">
                    {result.vector_hits.map((hit) => (
                      <article
                        key={hit.chunk_id}
                        className="rounded-md border border-[#CBD5E1] bg-[#F8FAFC] p-3.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="no-wrap-ctrl rounded bg-[#0F766E] px-2 py-0.5 font-mono text-xs font-semibold text-white">
                              {hit.account_id || "GLOBAL"}
                            </span>
                            <span className="text-sm font-semibold text-[#0F172A]">{hit.doc_title}</span>
                          </div>
                          <span className="no-wrap-ctrl rounded border border-[#CBD5E1] bg-white px-2 py-0.5 font-mono text-xs font-medium text-[#0F172A] tabular-nums">
                            cos {hit.similarity.toFixed(3)}
                          </span>
                        </div>
                        <p className="mt-1 font-mono text-xs text-[#475569]">{hit.section_ref}</p>
                        <blockquote className="mt-2 rounded border border-[#E2E8F0] bg-white p-2.5 text-sm leading-relaxed text-[#0F172A]">
                          &ldquo;{hit.content}&rdquo;
                        </blockquote>
                      </article>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Synthesized Grounded Answer + Citations */}
          <section className="rounded-lg border border-[#CBD5E1] bg-white p-4 shadow-sm sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-base font-semibold text-[#0F172A]">
                <ShieldCheck size={18} weight="bold" className="text-[#0D9488]" aria-hidden="true" />
                <span>Grounded Answer Synthesis</span>
              </h2>
              <span className="no-wrap-ctrl font-mono text-xs text-[#475569]">
                Zero-Fabrication Citation Check
              </span>
            </div>

            <GroundedMarkdown text={result.answer_markdown} />

            {result.citations.length > 0 && (
              <div
                tabIndex={0}
                aria-label="Grounded SQL and contract citations table"
                className="mt-4 overflow-x-auto rounded-md border border-[#CBD5E1]"
              >
                <table className="w-full border-collapse text-left text-xs">
                  <thead className="border-b border-[#CBD5E1] bg-[#F8FAFC] font-mono text-[#0F172A]">
                    <tr>
                      <th scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">
                        Account
                      </th>
                      <th scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">
                        SQL Cell Reference
                      </th>
                      <th scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">
                        Contract Clause
                      </th>
                      <th scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">
                        Credit Estimate
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E2E8F0]">
                    {result.citations.map((cit, idx) => (
                      <tr key={idx}>
                        <td className="whitespace-nowrap px-3 py-2 font-medium text-[#0F172A]">
                          {cit.account_name}{" "}
                          <span className="font-mono text-[#1D4ED8]">({cit.account_id})</span>
                        </td>
                        <td className="px-3 py-2 font-mono text-[#334155]">
                          [{cit.sql_ref}] {cit.metric_summary}
                        </td>
                        <td className="px-3 py-2 text-[#334155]">
                          {cit.contract_ref || "Not applicable"}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 font-mono font-semibold text-[#0F766E] tabular-nums">
                          {cit.suggested_credit_eur !== null
                            ? `${cit.suggested_credit_pct}% (EUR ${cit.suggested_credit_eur.toLocaleString("en-US", { minimumFractionDigits: 2 })})`
                            : "None"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* Finance/Ops Human Gate */}
          {outboxItems.length > 0 && (
            <section className="rounded-lg border border-[#CBD5E1] bg-white p-4 shadow-sm sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-base font-semibold text-[#0F172A]">
                    Finance &amp; Ops Credit Memo Queue
                  </h2>
                  <p className="text-xs text-[#475569]">
                    Explicit operator sign-off required before dispatching SLA credit memos.
                  </p>
                </div>

                <div className="w-full sm:w-80">
                  <label htmlFor="outbox-webhook-url" className="mb-1 block text-xs font-medium text-[#334155]">
                    Optional HTTPS webhook URL (SSRF-guarded)
                  </label>
                  <input
                    id="outbox-webhook-url"
                    type="url"
                    value={webhookUrl}
                    onChange={(e) => setWebhookUrl(e.target.value)}
                    placeholder="https://erp.example.com/hooks/sla"
                    className="w-full rounded border border-[#CBD5E1] bg-[#F8FAFC] px-2.5 py-1.5 font-mono text-xs text-[#0F172A] focus:border-[#2563EB] focus:outline-none"
                  />
                </div>
              </div>

              {actionToast && (
                <div
                  role="status"
                  className="mt-3 rounded-md border border-[#99F6E4] bg-[#F0FDFA] px-3 py-2 text-xs font-medium text-[#115E59]"
                >
                  {actionToast}
                </div>
              )}

              <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
                {outboxItems.map((prop) => {
                  const isPending = prop.status === "PENDING_APPROVAL";
                  const busy = resolvingId === prop.id;
                  return (
                    <div
                      key={prop.id}
                      className="flex flex-col justify-between rounded-md border border-[#CBD5E1] bg-[#F8FAFC] p-3.5"
                    >
                      <div>
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-sm font-semibold text-[#0F172A]">
                            {prop.account_name}{" "}
                            <span className="font-mono text-xs text-[#1D4ED8]">({prop.account_id})</span>
                          </span>
                          <span
                            className={`no-wrap-ctrl rounded px-2 py-0.5 font-mono text-xs font-semibold ${
                              prop.status === "PENDING_APPROVAL"
                                ? "bg-[#FEF3C7] text-[#92400E]"
                                : prop.status === "REJECTED"
                                  ? "bg-[#FEE2E2] text-[#991B1B]"
                                  : "bg-[#CCFBF1] text-[#115E59]"
                            }`}
                          >
                            {prop.status}
                          </span>
                        </div>
                        <p className="mt-1.5 font-mono text-sm font-semibold text-[#0F172A] tabular-nums">
                          {prop.credit_pct}% Credit = EUR{" "}
                          {prop.credit_amount_eur.toLocaleString("en-US", { minimumFractionDigits: 2 })}
                        </p>
                        <p className="mt-1 font-mono text-xs text-[#475569]">{prop.sql_citation}</p>
                        <p className="mt-1.5 text-xs leading-relaxed text-[#334155]">
                          {prop.contract_quote}
                        </p>
                      </div>

                      {isPending && (
                        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-[#E2E8F0] pt-3">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleOutboxAction(prop.id, "approve")}
                            className="no-wrap-ctrl inline-flex cursor-pointer items-center gap-1.5 rounded bg-[#0F766E] px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#115E59] disabled:opacity-50"
                          >
                            <CheckCircle size={14} weight="bold" aria-hidden="true" />
                            <span>
                              {busy ? "Saving..." : "Approve Credit Memo"}
                              <span className="sr-only"> for {prop.account_name}</span>
                            </span>
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleOutboxAction(prop.id, "reject")}
                            className="no-wrap-ctrl inline-flex cursor-pointer items-center gap-1.5 rounded border border-[#CBD5E1] bg-white px-3 py-1.5 text-xs font-medium text-[#334155] transition-colors hover:bg-[#FEF2F2] hover:text-[#B91C1C] disabled:opacity-50"
                          >
                            <XCircle size={14} aria-hidden="true" />
                            <span>
                              Reject<span className="sr-only"> credit memo for {prop.account_name}</span>
                            </span>
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
