"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { ClockCounterClockwise, Database, GitBranch, TerminalWindow } from "@phosphor-icons/react";

interface HealthState {
  status: string;
  storage_backend: string;
  gemini_configured: boolean;
}

const NAV_ITEMS = [
  { href: "/", label: "Workbench", Icon: TerminalWindow },
  { href: "/schema", label: "Schema & Loader", Icon: Database },
  { href: "/history", label: "Audit Ledger", Icon: ClockCounterClockwise },
] as const;

export function Navbar() {
  const pathname = usePathname();
  const [health, setHealth] = useState<HealthState | null>(null);

  useEffect(() => {
    let active = true;
    fetch("/api/health")
      .then((res) => (res.ok ? res.json() : null))
      .then((data: HealthState | null) => {
        if (active && data) setHealth(data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const backendLabel =
    health?.storage_backend === "supabase_pgvector"
      ? "Supabase pgvector"
      : health?.storage_backend === "sqlite"
        ? "SQLite WAL"
        : "Connecting";

  return (
    <header className="no-print sticky top-0 z-30 border-b border-[#CBD5E1] bg-white/95 backdrop-blur-sm">
      <div className="mx-auto flex w-full max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6 lg:px-8">
        <div className="flex items-center gap-3">
          <Link
            href="/"
            className="no-wrap-ctrl inline-flex items-center gap-2 rounded-md px-1 py-0.5 text-[#0F172A] transition-colors hover:text-[#2563EB]"
          >
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-md bg-[#0B1120] text-[#5EEAD4]">
              <GitBranch size={18} weight="bold" aria-hidden="true" />
            </span>
            <span className="font-mono text-base font-semibold tracking-tight">sqlrag</span>
          </Link>
          <span className="hidden text-xs font-medium text-[#475569] sm:inline">
            Dual-Plane SQL + pgvector Router
          </span>
        </div>

        <nav aria-label="Primary navigation" className="flex max-w-full items-center gap-1.5 overflow-x-auto pb-0.5">
          {NAV_ITEMS.map(({ href, label, Icon }) => {
            const active = pathname === href;
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={`no-wrap-ctrl inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-sm font-medium transition-colors ${
                  active
                    ? "border-[#2563EB] bg-[#EFF6FF] text-[#1D4ED8]"
                    : "border-transparent text-[#334155] hover:border-[#CBD5E1] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                }`}
              >
                <Icon size={16} weight={active ? "bold" : "regular"} aria-hidden="true" />
                <span>{label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="no-wrap-ctrl hidden items-center gap-2 md:flex">
          <span className="no-wrap-ctrl inline-flex items-center gap-1.5 rounded-md border border-[#CBD5E1] bg-[#F8FAFC] px-2.5 py-1 font-mono text-xs font-medium text-[#0F172A]">
            <span
              className={`h-2 w-2 rounded-full ${
                health ? "bg-[#0D9488]" : "bg-[#94A3B8]"
              }`}
              aria-hidden="true"
            />
            <span>{backendLabel}</span>
          </span>
        </div>
      </div>
    </header>
  );
}
