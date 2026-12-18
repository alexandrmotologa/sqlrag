"use client";

import { useState } from "react";
import { Check, Copy, LockSimple, PencilSimple, Play, ShieldWarning } from "@phosphor-icons/react";
import type { AstGuardResult, Dialect } from "@/lib/types";

interface AstTerminalProps {
  astGuard: AstGuardResult;
  activeDialect: Dialect;
  onDialectChange: (d: Dialect) => void;
  onExecuteCustomSql: (sql: string) => void;
  loading: boolean;
}

export function AstTerminal({
  astGuard,
  activeDialect,
  onDialectChange,
  onExecuteCustomSql,
  loading,
}: AstTerminalProps) {
  const [editing, setEditing] = useState(false);
  const [draftSql, setDraftSql] = useState("");
  const [copied, setCopied] = useState(false);

  const displayedSql =
    activeDialect === "postgresql"
      ? astGuard.postgres_sql || astGuard.logical_sql || "-- SQL branch skipped for this route"
      : astGuard.mysql_sql || astGuard.logical_sql || "-- SQL branch skipped for this route";

  function startEditing() {
    setDraftSql(astGuard.logical_sql || displayedSql);
    setEditing(true);
  }

  async function copySql() {
    try {
      await navigator.clipboard.writeText(displayedSql);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      // Clipboard API unavailable in headless context
    }
  }

  const isBlocked = !astGuard.allowed;
  const isSkipped = astGuard.decision === "SKIPPED";

  return (
    <section
      aria-label="SQL AST Guard Terminal"
      className="overflow-hidden rounded-lg border border-[#1E293B] bg-[#0B1120] text-[#E2E8F0] shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1E293B] bg-[#0F172A] px-3.5 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`no-wrap-ctrl inline-flex items-center gap-1.5 rounded px-2 py-0.5 font-mono text-xs font-semibold ${
              isBlocked
                ? "bg-[#7F1D1D] text-[#FECACA]"
                : isSkipped
                  ? "bg-[#1E293B] text-[#CBD5E1]"
                  : "bg-[#134E4A] text-[#99F6E4]"
            }`}
          >
            {isBlocked ? (
              <ShieldWarning size={14} weight="bold" aria-hidden="true" />
            ) : (
              <LockSimple size={14} weight="bold" aria-hidden="true" />
            )}
            <span>{astGuard.decision}</span>
          </span>

          {astGuard.limit_applied !== null && (
            <span className="no-wrap-ctrl rounded bg-[#1E293B] px-2 py-0.5 font-mono text-xs text-[#93C5FD] tabular-nums">
              LIMIT {astGuard.limit_applied}
              {astGuard.limit_clamped ? " (CLAMPED)" : ""}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div
            role="group"
            aria-label="Terminal SQL dialect preview"
            className="inline-flex rounded border border-[#334155] bg-[#0B1120] p-0.5"
          >
            <button
              type="button"
              onClick={() => onDialectChange("postgresql")}
              aria-pressed={activeDialect === "postgresql"}
              className={`no-wrap-ctrl cursor-pointer rounded px-2 py-1 font-mono text-xs font-medium transition-colors ${
                activeDialect === "postgresql"
                  ? "bg-[#2563EB] text-white"
                  : "text-[#CBD5E1] hover:text-white"
              }`}
            >
              PostgreSQL
            </button>
            <button
              type="button"
              onClick={() => onDialectChange("mysql")}
              aria-pressed={activeDialect === "mysql"}
              className={`no-wrap-ctrl cursor-pointer rounded px-2 py-1 font-mono text-xs font-medium transition-colors ${
                activeDialect === "mysql"
                  ? "bg-[#2563EB] text-white"
                  : "text-[#CBD5E1] hover:text-white"
              }`}
            >
              MySQL
            </button>
          </div>

          <button
            type="button"
            onClick={copySql}
            aria-label="Copy SQL query"
            className="no-wrap-ctrl inline-flex cursor-pointer items-center gap-1 rounded border border-[#334155] bg-[#1E293B] px-2 py-1 font-mono text-xs text-[#E2E8F0] transition-colors hover:border-[#475569] hover:text-white"
          >
            {copied ? (
              <Check size={13} weight="bold" aria-hidden="true" />
            ) : (
              <Copy size={13} aria-hidden="true" />
            )}
            <span>{copied ? "Copied" : "Copy"}</span>
          </button>

          {!editing && (
            <button
              type="button"
              onClick={startEditing}
              className="no-wrap-ctrl inline-flex cursor-pointer items-center gap-1 rounded border border-[#334155] bg-[#1E293B] px-2 py-1 font-mono text-xs text-[#E2E8F0] transition-colors hover:border-[#475569] hover:text-white"
            >
              <PencilSimple size={13} aria-hidden="true" />
              <span>Edit SQL</span>
            </button>
          )}
        </div>
      </div>

      {editing ? (
        <div className="p-3.5">
          <label
            htmlFor="custom-sql-editor"
            className="mb-1.5 block font-mono text-xs font-medium text-[#93C5FD]"
          >
            Custom SQL probe (validated by sqlglot AST Guard)
          </label>
          <textarea
            id="custom-sql-editor"
            rows={5}
            value={draftSql}
            onChange={(e) => setDraftSql(e.target.value)}
            className="w-full rounded border border-[#334155] bg-[#060A14] p-2.5 font-mono text-xs leading-relaxed text-[#F8FAFC] focus:border-[#3B82F6] focus:outline-none"
          />
          <div className="mt-2.5 flex flex-wrap items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => setEditing(false)}
              className="no-wrap-ctrl cursor-pointer rounded border border-[#334155] px-3 py-1.5 text-xs font-medium text-[#CBD5E1] hover:text-white"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={loading || !draftSql.trim()}
              onClick={() => {
                onExecuteCustomSql(draftSql);
                setEditing(false);
              }}
              className="no-wrap-ctrl inline-flex cursor-pointer items-center gap-1.5 rounded bg-[#2563EB] px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Play size={13} weight="fill" aria-hidden="true" />
              <span>Run Through AST Guard</span>
            </button>
          </div>
        </div>
      ) : (
        <div className="p-3.5">
          <pre
            tabIndex={0}
            aria-label="Transpiled SQL query"
            className="overflow-x-auto rounded font-mono text-xs leading-relaxed text-[#E2E8F0]"
          >
            <code>{displayedSql}</code>
          </pre>
        </div>
      )}

      <div
        role={isBlocked ? "alert" : undefined}
        className={`border-t px-3.5 py-2 font-mono text-xs ${
          isBlocked
            ? "border-[#7F1D1D] bg-[#450A0A] text-[#FECACA]"
            : "border-[#1E293B] bg-[#0F172A] text-[#CBD5E1]"
        }`}
      >
        {astGuard.reason}
      </div>
    </section>
  );
}
