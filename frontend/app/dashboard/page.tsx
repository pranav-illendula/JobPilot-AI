"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/app-shell";
import { api } from "@/lib/api";

type Summary = { total_relevant:number; excellent:number; strong:number; stretch:number; ineligible_count:number; newly_discovered:number; upcoming_deadlines:number; saved_count:number; applied_count:number; unread_notifications:number };

export default function DashboardPage() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<Summary>("/api/v1/dashboard/summary").then(setSummary).catch(e => setError(e.message));
  }, []);
  const cards = summary ? [
    ["Relevant jobs", summary.total_relevant],
    ["Excellent matches", summary.excellent],
    ["Strong matches", summary.strong],
    ["Stretch matches", summary.stretch],
    ["Saved jobs", summary.saved_count],
    ["Applications", summary.applied_count],
    ["Upcoming deadlines", summary.upcoming_deadlines],
    ["Unread notifications", summary.unread_notifications],
  ] : [];
  return (
    <AppShell>
      <div className="flex flex-col sm:flex-row items-start sm:items-end justify-between gap-5 mb-8 border-b border-[var(--line)] pb-6">
        <div><div className="eyebrow">Today’s desk</div><h1 className="display mt-2 text-5xl">Opportunity overview</h1></div>
        <Link className="btn accent" href="/jobs">Review opportunities <span aria-hidden="true">→</span></Link>
      </div>
      {error && <div className="toast-error mb-5">{error}</div>}
      <div className="grid sm:grid-cols-2 xl:grid-cols-4 border-t border-l border-[var(--line)]">
        {cards.map(([label, value]) => (
          <div key={String(label)} className="min-h-36 border-r border-b border-[var(--line)] bg-[var(--surface)] p-5">
            <div className="text-sm font-bold text-[var(--muted)]">{label}</div>
            <div className="display mt-5 text-6xl">{value}</div>
          </div>
        ))}
      </div>
      {summary && <div className="grid lg:grid-cols-[1.25fr_.75fr] gap-5 mt-6">
        <div className="card relative overflow-hidden p-7">
          <div className="eyebrow">Discovery pulse</div>
          <div className="mt-5 display text-4xl">{summary.newly_discovered} new leads</div>
          <p className="mt-3 max-w-md text-sm leading-6 muted">Fresh listings have been checked against your profile. Open the desk to filter them by fit and work preferences.</p>
          <div className="mt-6 h-2 bg-[var(--canvas)]"><div className="h-full w-[64%] bg-[var(--lime)]" /></div>
        </div>
        <div className="card p-7 bg-[var(--ink)] text-white">
          <div className="eyebrow !text-[var(--lime)]">Hard eligibility</div>
          <div className="display mt-5 text-5xl">{summary.ineligible_count}</div>
          <p className="mt-3 text-sm leading-6 text-[#c7d0dc]">Listings are separated from strong matches instead of inflating your score.</p>
        </div>
      </div>}
    </AppShell>
  );
}
