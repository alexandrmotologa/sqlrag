"use client";

import { useCallback, useEffect, useState } from "react";
import { CircleNotch, Database, FileArrowUp, FileText, Table } from "@phosphor-icons/react";
import { getOrCreateSessionKey, type SchemaSummary } from "@/lib/types";

type IngestKind = "contract_markdown" | "accounts_csv" | "incidents_csv" | "invoices_csv";

const SAMPLE_TEMPLATES: Record<IngestKind, string> = {
  contract_markdown: `# Section 12 - Dedicated Support Addendum\nIf RheinCloud GmbH experiences a Priority-1 database outage exceeding 30 minutes, dedicated engineering escalation begins within 10 minutes and adds a 5% bonus SLA credit.`,
  accounts_csv: `account_id,name,country,segment,arr_eur,sla_tier,status\nACC-201,Hanseatic AI GmbH,DE,Enterprise,164000,Platinum-99.99,Active`,
  incidents_csv: `incident_id,account_id,severity,quarter,downtime_minutes,root_cause,occurred_at\nINC-901,ACC-201,P1,Q4,45,Eu-central storage failback delay,2026-12-10`,
  invoices_csv: `invoice_id,account_id,quarter,amount_eur,status,issued_at\nINV-2026-Q4-201,ACC-201,Q4,41000,Open,2026-10-01`,
};

export default function SchemaPage() {
  const [schema, setSchema] = useState<SchemaSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [kind, setKind] = useState<IngestKind>("contract_markdown");
  const [docTitle, setDocTitle] = useState("RheinCloud Addendum 2027");
  const [accountId, setAccountId] = useState("ACC-101");
  const [content, setContent] = useState(SAMPLE_TEMPLATES.contract_markdown);
  const [submitting, setSubmitting] = useState(false);
  const [statusMsg, setStatusMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const loadSchema = useCallback(async () => {
    setLoading(true);
    try {
      const sessionKey = getOrCreateSessionKey();
      const res = await fetch(`/api/schema?session_key=${encodeURIComponent(sessionKey)}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as SchemaSummary;
      setSchema(data);
    } catch {
      setStatusMsg({ ok: false, text: "Failed to load database schema metadata." });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSchema();
  }, [loadSchema]);

  function handleKindChange(next: IngestKind) {
    setKind(next);
    setContent(SAMPLE_TEMPLATES[next]);
    setStatusMsg(null);
  }

  async function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 4 * 1024 * 1024) {
      setStatusMsg({ ok: false, text: "File exceeds the 4 MB upload limit." });
      return;
    }
    const text = await file.text();
    if (text.length > 20000) {
      setStatusMsg({
        ok: false,
        text: `File has ${text.length.toLocaleString()} characters; maximum accepted payload is 20,000 characters.`,
      });
      return;
    }
    const lower = file.name.toLowerCase();
    if (lower.endsWith(".md") || lower.endsWith(".markdown") || lower.endsWith(".txt")) {
      setKind("contract_markdown");
      setDocTitle(file.name.replace(/\.(md|markdown|txt)$/i, ""));
    } else if (lower.includes("incident")) {
      setKind("incidents_csv");
    } else if (lower.includes("invoice")) {
      setKind("invoices_csv");
    } else if (lower.endsWith(".csv")) {
      setKind("accounts_csv");
    }
    setContent(text);
    setStatusMsg({ ok: true, text: `Loaded '${file.name}' (${text.length.toLocaleString()} chars). Review and click Ingest & Embed.` });
  }

  async function handleIngest(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setStatusMsg(null);
    try {
      const sessionKey = getOrCreateSessionKey();
      const res = await fetch("/api/ingest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_key: sessionKey,
          kind,
          doc_title: docTitle.trim() || "Custom Document",
          account_id: accountId.trim() || null,
          content,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data?.detail || `Ingest failed (${res.status})`);
      }
      setStatusMsg({
        ok: true,
        text: `Ingested ${data.ingested} record(s) into ${data.storage_backend} workspace.`,
      });
      await loadSchema();
    } catch (err) {
      setStatusMsg({
        ok: false,
        text: err instanceof Error ? err.message : "Unable to ingest payload.",
      });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#0F172A] sm:text-2xl">
            Database Schema &amp; Data Loader
          </h1>
          <p className="mt-1 text-sm text-[#334155]">
            Allowlisted relational tables and pgvector HNSW document store isolated per session workspace.
          </p>
        </div>
        {schema && (
          <span className="no-wrap-ctrl rounded-md border border-[#CBD5E1] bg-white px-3 py-1.5 font-mono text-xs font-medium text-[#0F172A]">
            Index: {schema.vector_index.engine} ({schema.vector_index.dimensions}d, {schema.vector_index.metric})
          </span>
        )}
      </div>

      {loading && !schema ? (
        <div className="flex items-center gap-2 rounded-lg border border-[#CBD5E1] bg-white p-6 text-sm text-[#334155]">
          <CircleNotch size={18} className="animate-spin" aria-hidden="true" />
          <span>Loading schema metadata...</span>
        </div>
      ) : (
        schema && (
          <>
            <section aria-label="Allowlisted SQL tables" className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
              {Object.entries(schema.tables).map(([tableName, columns]) => (
                <div key={tableName} className="rounded-lg border border-[#CBD5E1] bg-white p-4 shadow-sm">
                  <div className="flex items-center justify-between gap-2 border-b border-[#E2E8F0] pb-2.5">
                    <h2 className="flex items-center gap-1.5 font-mono text-sm font-semibold text-[#0F172A]">
                      <Table size={16} className="text-[#2563EB]" aria-hidden="true" />
                      <span>{tableName}</span>
                    </h2>
                    <span className="no-wrap-ctrl rounded bg-[#EFF6FF] px-2 py-0.5 font-mono text-xs font-semibold text-[#1D4ED8] tabular-nums">
                      {schema.counts[tableName] ?? 0} rows
                    </span>
                  </div>
                  <ul className="mt-2.5 space-y-1 font-mono text-xs text-[#334155]">
                    {columns.map((col) => (
                      <li key={col} className="flex items-center justify-between">
                        <span>{col}</span>
                        {(col === "account_id" || col.endsWith("_id")) && (
                          <span className="text-[11px] text-[#0F766E]">KEY</span>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </section>

            <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
              <section className="rounded-lg border border-[#CBD5E1] bg-white p-4 shadow-sm sm:p-5 lg:col-span-6">
                <h2 className="flex items-center gap-2 text-base font-semibold text-[#0F172A]">
                  <FileArrowUp size={18} weight="bold" className="text-[#2563EB]" aria-hidden="true" />
                  <span>Ingest Custom CSV Rows or Contract Markdown</span>
                </h2>

                <form onSubmit={handleIngest} className="mt-4 space-y-3.5">
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label htmlFor="ingest-kind" className="mb-1 block text-xs font-medium text-[#0F172A]">
                        Payload Type
                      </label>
                      <select
                        id="ingest-kind"
                        value={kind}
                        onChange={(e) => handleKindChange(e.target.value as IngestKind)}
                        className="w-full rounded-md border border-[#CBD5E1] bg-[#F8FAFC] px-3 py-2 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none"
                      >
                        <option value="contract_markdown">Contract Markdown (pgvector)</option>
                        <option value="accounts_csv">Accounts CSV (SQL)</option>
                        <option value="incidents_csv">Incidents CSV (SQL)</option>
                        <option value="invoices_csv">Invoices CSV (SQL)</option>
                      </select>
                    </div>

                    <div>
                      <label htmlFor="ingest-account-id" className="mb-1 block text-xs font-medium text-[#0F172A]">
                        Account ID Scope (optional for global policy)
                      </label>
                      <input
                        id="ingest-account-id"
                        type="text"
                        value={accountId}
                        onChange={(e) => setAccountId(e.target.value)}
                        placeholder="ACC-101"
                        className="w-full rounded-md border border-[#CBD5E1] bg-[#F8FAFC] px-3 py-2 font-mono text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none"
                      />
                    </div>
                  </div>

                  {kind === "contract_markdown" && (
                    <div>
                      <label htmlFor="ingest-doc-title" className="mb-1 block text-xs font-medium text-[#0F172A]">
                        Document Title
                      </label>
                      <input
                        id="ingest-doc-title"
                        type="text"
                        value={docTitle}
                        onChange={(e) => setDocTitle(e.target.value)}
                        className="w-full rounded-md border border-[#CBD5E1] bg-[#F8FAFC] px-3 py-2 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none"
                      />
                    </div>
                  )}

                  <div>
                    <label htmlFor="ingest-file-input" className="mb-1 block text-xs font-medium text-[#0F172A]">
                      Upload CSV or Markdown file (max 4 MB / 20,000 characters)
                    </label>
                    <input
                      id="ingest-file-input"
                      type="file"
                      accept=".csv,.md,.markdown,.txt"
                      onChange={(e) => void handleFileUpload(e)}
                      className="block w-full cursor-pointer rounded-md border border-[#CBD5E1] bg-[#F8FAFC] px-3 py-1.5 text-xs text-[#334155] file:mr-3 file:cursor-pointer file:rounded file:border-0 file:bg-[#0F172A] file:px-2.5 file:py-1 file:text-xs file:font-semibold file:text-white hover:file:bg-[#1E293B]"
                    />
                  </div>

                  <div>
                    <label htmlFor="ingest-content" className="mb-1 block text-xs font-medium text-[#0F172A]">
                      CSV or Markdown Content (max 20,000 characters)
                    </label>
                    <textarea
                      id="ingest-content"
                      rows={6}
                      maxLength={20000}
                      value={content}
                      onChange={(e) => setContent(e.target.value)}
                      className="w-full rounded-md border border-[#CBD5E1] bg-[#0B1120] p-3 font-mono text-xs leading-relaxed text-[#E2E8F0] focus:border-[#2563EB] focus:outline-none"
                    />
                  </div>

                  {statusMsg && (
                    <div
                      role="status"
                      className={`rounded-md border px-3 py-2 text-xs font-medium ${
                        statusMsg.ok
                          ? "border-[#99F6E4] bg-[#F0FDFA] text-[#115E59]"
                          : "border-[#FCA5A5] bg-[#FEF2F2] text-[#991B1B]"
                      }`}
                    >
                      {statusMsg.text}
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="submit"
                      disabled={submitting || !content.trim()}
                      className="no-wrap-ctrl inline-flex cursor-pointer items-center gap-2 rounded-md bg-[#2563EB] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#1D4ED8] disabled:opacity-50"
                    >
                      {submitting && <CircleNotch size={15} className="animate-spin" aria-hidden="true" />}
                      <span>{submitting ? "Indexing..." : "Ingest & Embed"}</span>
                    </button>
                  </div>
                </form>
              </section>

              <section className="rounded-lg border border-[#CBD5E1] bg-white p-4 shadow-sm sm:p-5 lg:col-span-6">
                <div className="mb-3 flex items-center justify-between gap-2">
                  <h2 className="flex items-center gap-2 text-base font-semibold text-[#0F172A]">
                    <FileText size={18} weight="bold" className="text-[#0D9488]" aria-hidden="true" />
                    <span>Indexed pgvector Chunks ({schema.counts.doc_chunks ?? 0})</span>
                  </h2>
                  <span className="no-wrap-ctrl inline-flex items-center gap-1 font-mono text-xs text-[#475569]">
                    <Database size={13} aria-hidden="true" />
                    <span>384-dim cosine</span>
                  </span>
                </div>

                <div
                  tabIndex={0}
                  aria-label="Indexed pgvector contract chunks"
                  className="max-h-[420px] space-y-2.5 overflow-y-auto pr-1"
                >
                  {schema.sample_chunks.map((chk) => (
                    <div key={chk.chunk_id} className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-[#0F172A]">{chk.doc_title}</span>
                        <span className="no-wrap-ctrl rounded bg-[#0F766E] px-2 py-0.5 font-mono text-[11px] font-semibold text-white">
                          {chk.account_id || "GLOBAL"}
                        </span>
                      </div>
                      <p className="mt-0.5 font-mono text-[11px] text-[#475569]">{chk.section_ref}</p>
                      <p className="mt-1.5 text-xs leading-relaxed text-[#334155]">{chk.content}</p>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          </>
        )
      )}
    </div>
  );
}
