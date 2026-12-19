"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { useAuth } from "@/components/auth-provider";

const links = [
  ["Overview", "/dashboard"],
  ["Opportunities", "/jobs"],
  ["Applications", "/applications"],
  ["Resumes", "/resumes"],
  ["Updates", "/notifications"],
  ["Profile", "/profile"],
  ["Settings", "/settings"],
];

export function AppShell({ children }: { children: ReactNode }) {
  const { user, loading, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, router, user]);
  if (loading) return <div className="min-h-screen grid place-items-center">Loading...</div>;
  if (!user) return null;

  async function onLogout() {
    await logout();
    router.replace("/login");
  }

  return (
    <div className="min-h-screen flex">
      <aside className="w-[248px] shrink-0 border-r border-[var(--line)] bg-[var(--surface)] px-5 py-6 hidden md:flex flex-col">
        <div className="mb-8 px-1">
          <div className="display text-[29px]">JobPilot</div>
          <div className="mt-1 text-xs font-bold tracking-[.16em] text-[var(--blue)]">CAREER COMMAND</div>
        </div>
        <nav className="space-y-1 border-l border-[var(--line)]">
          {links.map(([label, href], index) => (
            <Link key={href} href={href} className={`group flex items-center gap-3 border-l-2 px-3 py-2.5 text-sm font-bold -ml-px ${pathname === href ? "border-[var(--blue)] bg-[var(--soft-blue)] text-[var(--blue-dark)]" : "border-transparent text-[#667087] hover:border-[#b8c1b8] hover:text-[var(--ink)]"}`}>
              <span className="w-5 text-[10px] font-black text-[#9aa397]">{String(index + 1).padStart(2,"0")}</span>
              {label}
            </Link>
          ))}
        </nav>
        <div className="mt-auto border-t border-[var(--line)] pt-4">
          <div className="px-2 text-sm font-bold truncate">{user.full_name || user.email}</div>
          <button className="btn w-full mt-3" onClick={onLogout}>Log out</button>
        </div>
      </aside>
      <main className="flex-1 min-w-0">
        <header className="h-16 border-b border-[var(--line)] bg-[rgba(255,254,249,.92)] px-5 md:px-8 flex items-center justify-between">
          <Link href="/dashboard" className="display text-xl md:hidden">JobPilot</Link>
          <div className="hidden md:block">
            <div className="eyebrow">Candidate desk</div>
            <div className="mt-1 text-sm font-bold">{user.full_name || "Candidate"}</div>
          </div>
          <div className="flex gap-2 md:hidden">
            {links.slice(0, 5).map(([label, href]) => <Link key={href} href={href} className="text-xs font-bold px-2 py-1">{label}</Link>)}
          </div>
        </header>
        <div className="p-5 md:p-8 max-w-[1400px] mx-auto">{children}</div>
      </main>
    </div>
  );
}
