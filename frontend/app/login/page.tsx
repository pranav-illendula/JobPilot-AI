"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, setToken } from "@/lib/api";
import { useAuth } from "@/components/auth-provider";

export default function LoginPage() {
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
      const response = await api<{ access_token: string }>("/api/v1/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
      setToken(response.access_token);
      const user = await refreshUser();
      router.replace(user?.onboarding_completed ? "/dashboard" : "/onboarding");
    } catch (e) { setError(e instanceof Error ? e.message : "Login failed"); }
    finally { setBusy(false); }
  }

  return (
    <main className="min-h-screen grid lg:grid-cols-[1.18fr_.82fr]">
      <section className="hidden lg:flex relative overflow-hidden flex-col justify-between bg-[var(--ink)] p-12 text-white">
        <div className="absolute -right-20 top-20 h-80 w-80 rounded-full border-[60px] border-[rgba(216,238,120,.10)]" />
        <div className="relative"><div className="display text-[38px]">JobPilot</div><div className="mt-2 text-xs font-black tracking-[.18em] text-[var(--lime)]">CAREER COMMAND</div></div>
        <div className="relative max-w-xl">
          <div className="eyebrow !text-[var(--lime)]">The next move, mapped</div>
          <h1 className="display mt-5 text-6xl">Find work that fits, not noise that distracts.</h1>
          <p className="mt-6 max-w-lg text-base leading-7 text-[#bdc8d6]">One workspace for opportunity discovery, honest match scoring, resume review, and application tracking.</p>
        </div>
        <div className="relative flex gap-8 text-xs font-bold text-[#bdc8d6]"><span>Human approval stays central</span><span>No automated submissions</span></div>
      </section>
      <section className="grid place-items-center p-6">
        <div className="w-full max-w-md">
          <div className="lg:hidden mb-10"><div className="display text-3xl">JobPilot</div><div className="eyebrow mt-2">Career command</div></div>
          <h1 className="display text-5xl">Welcome back.</h1>
          <p className="muted mt-4 text-sm">Continue to your opportunity desk.</p>
          {error && <div className="toast-error mt-5">{error}</div>}
          <form onSubmit={submit} className="mt-7 space-y-5">
            <div><label className="label">Email</label><input className="field" type="email" value={email} onChange={e => setEmail(e.target.value)} required /></div>
            <div><label className="label">Password</label><input className="field" type="password" value={password} onChange={e => setPassword(e.target.value)} required /></div>
            <button className="btn primary w-full" disabled={busy}>{busy ? "Opening your desk..." : "Sign in"}</button>
          </form>
          <div className="rule my-6" />
          <div className="grid grid-cols-2 gap-3">
            <button className="btn" onClick={async()=>{try{const r=await api<{authorization_url:string}>("/api/v1/auth/oauth/google/login");window.location.assign(r.authorization_url)}catch(e){setError(e instanceof Error?e.message:"OAuth unavailable")}}}>Continue with Google</button>
            <button className="btn" onClick={async()=>{try{const r=await api<{authorization_url:string}>("/api/v1/auth/oauth/github/login");window.location.assign(r.authorization_url)}catch(e){setError(e instanceof Error?e.message:"OAuth unavailable")}}}>Continue with GitHub</button>
          </div>
          <p className="text-sm muted mt-6">New to JobPilot? <Link className="font-bold text-[var(--blue)]" href="/register">Create an account</Link></p>
        </div>
      </section>
    </main>
  );
}
