"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, setToken } from "@/lib/api";
import { useAuth } from "@/components/auth-provider";

export default function RegisterPage() {
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const { refreshUser } = useAuth();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      const response = await api<{ access_token: string }>("/api/v1/auth/register", { method: "POST", body: JSON.stringify({ full_name: fullName, email, password }) });
      setToken(response.access_token);
      await refreshUser();
      router.replace("/onboarding");
    } catch (e) { setError(e instanceof Error ? e.message : "Registration failed"); }
    finally { setBusy(false); }
  }

  return (
    <main className="min-h-screen grid lg:grid-cols-[.82fr_1.18fr]">
      <section className="grid place-items-center p-6 order-2 lg:order-1">
        <div className="w-full max-w-md">
          <div className="lg:hidden mb-10"><div className="display text-3xl">JobPilot</div></div>
          <h1 className="display text-5xl">Set your direction.</h1>
          <p className="muted mt-4 text-sm">Create an account, then answer the 15-question profile.</p>
          {error && <div className="toast-error mt-5">{error}</div>}
          <form onSubmit={submit} className="mt-7 space-y-5">
            <div><label className="label">Full name</label><input className="field" value={fullName} onChange={e => setFullName(e.target.value)} /></div>
            <div><label className="label">Email</label><input className="field" type="email" value={email} onChange={e => setEmail(e.target.value)} required /></div>
            <div><label className="label">Password</label><input className="field" type="password" minLength={8} value={password} onChange={e => setPassword(e.target.value)} required /></div>
            <button className="btn primary w-full" disabled={busy}>{busy ? "Creating..." : "Create account"}</button>
          </form>
          <p className="text-sm muted mt-6">Already registered? <Link className="font-bold text-[var(--blue)]" href="/login">Sign in</Link></p>
        </div>
      </section>
      <section className="hidden lg:flex relative overflow-hidden flex-col justify-end bg-[var(--lime)] p-12 order-1 lg:order-2">
        <div className="absolute left-12 top-12 text-xs font-black tracking-[.18em] text-[var(--ink)]">A PERSONAL SEARCH DESK</div>
        <div className="absolute right-10 top-28 grid grid-cols-3 gap-3 opacity-70">{Array.from({length:9}).map((_,i)=><div key={i} className="h-12 w-12 border border-[rgba(22,36,58,.25)]" />)}</div>
        <div className="relative max-w-xl">
          <div className="display text-[84px] leading-[.82]">Build a<br/>clearer search.</div>
          <p className="mt-8 max-w-md font-semibold leading-7">Your skills, constraints, and preferred work shape every match.</p>
        </div>
      </section>
    </main>
  );
}
