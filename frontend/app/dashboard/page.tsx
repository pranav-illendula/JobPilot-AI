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
      <div className="flex items-end justify-between mb-6">
        <div><h1 className="text-2xl font-black">Career dashboard</h1><p className="muted text-sm mt-1">Your personalized opportunity overview</p></div>
        <Link className="btn primary" href="/jobs">Explore job feed</Link>
      </div>
      {error && <div className="toast-error mb-5">{error}</div>}
      <div className="grid sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {cards.map(([label, value]) => (
          <div key={String(label)} className="card p-5">
            <div className="text-sm muted font-bold">{label}</div>
            <div className="text-3xl font-black mt-2">{value}</div>
          </div>
        ))}
      </div>
      {summary && <div className="grid lg:grid-cols-2 gap-5 mt-5">
        <div className="card p-5"><h2 className="font-black mb-2">Discovery status</h2><p className="text-sm muted">{summary.newly_discovered} newly discovered listings need review.</p></div>
        <div className="card p-5"><h2 className="font-black mb-2">Eligibility</h2><p className="text-sm muted">{summary.ineligible_count} listings are marked ineligible based on hard constraints.</p></div>
      </div>}
    </AppShell>
  );
}
