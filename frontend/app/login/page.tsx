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
    <main className="min-h-screen grid place-items-center p-5">
      <div className="card w-full max-w-md p-7">
        <h1 className="text-2xl font-black mb-1">Welcome back</h1>
        <p className="muted text-sm mb-6">Sign in to your JobPilot workspace.</p>
        {error && <div className="toast-error mb-4">{error}</div>}
        <form onSubmit={submit} className="space-y-4">
          <div><label className="label">Email</label><input className="field" type="email" value={email} onChange={e => setEmail(e.target.value)} required /></div>
          <div><label className="label">Password</label><input className="field" type="password" value={password} onChange={e => setPassword(e.target.value)} required /></div>
          <button className="btn primary w-full" disabled={busy}>{busy ? "Signing in..." : "Sign in"}</button>
        </form>
        <div className="mt-4 grid grid-cols-2 gap-2">
          <button className="btn" onClick={async()=>{try{const r=await api<{authorization_url:string}>("/api/v1/auth/oauth/google/login");window.location.href=r.authorization_url}catch(e){setError(e instanceof Error?e.message:"OAuth unavailable")}}}>Google</button>
          <button className="btn" onClick={async()=>{try{const r=await api<{authorization_url:string}>("/api/v1/auth/oauth/github/login");window.location.href=r.authorization_url}catch(e){setError(e instanceof Error?e.message:"OAuth unavailable")}}}>GitHub</button>
        </div>
        <p className="text-sm muted mt-5 text-center">New here? <Link className="font-bold text-[var(--blue)]" href="/register">Create account</Link></p>
      </div>
    </main>
  );
}
