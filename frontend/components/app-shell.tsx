"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { useAuth } from "@/components/auth-provider";

const links = [
  ["Dashboard", "/dashboard"],
  ["Job Feed", "/jobs"],
  ["Applications", "/applications"],
  ["Resumes", "/resumes"],
  ["Notifications", "/notifications"],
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
      <aside className="w-[232px] shrink-0 border-r border-[var(--line)] bg-white px-4 py-5 hidden md:flex flex-col">
        <div className="px-2 mb-7">
          <div className="font-black text-xl"><span className="text-[var(--blue)]">JobPilot</span> AI</div>
          <div className="text-xs muted mt-1">Candidate workspace</div>
        </div>
        <nav className="space-y-1">
          {links.map(([label, href]) => (
            <Link key={href} href={href} className={`block rounded-lg px-3 py-2.5 text-sm font-bold ${pathname === href ? "bg-[#edf2ff] text-[var(--blue)]" : "text-[#667087] hover:bg-[#f6f7fb]"}`}>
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
        <header className="h-16 border-b border-[var(--line)] bg-white px-5 md:px-8 flex items-center justify-between">
          <Link href="/dashboard" className="font-black md:hidden">JobPilot AI</Link>
          <div className="text-sm muted hidden md:block">Welcome back, {user.full_name || "Candidate"}</div>
          <div className="flex gap-2 md:hidden">
            {links.slice(0, 5).map(([label, href]) => <Link key={href} href={href} className="text-xs font-bold px-2 py-1">{label}</Link>)}
          </div>
        </header>
        <div className="p-5 md:p-8 max-w-[1400px] mx-auto">{children}</div>
      </main>
    </div>
  );
}
