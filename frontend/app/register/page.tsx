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
    <main className="min-h-screen grid place-items-center p-5">
      <div className="card w-full max-w-md p-7">
        <h1 className="text-2xl font-black mb-1">Create your account</h1>
        <p className="muted text-sm mb-6">Start discovering relevant opportunities.</p>
        {error && <div className="toast-error mb-4">{error}</div>}
        <form onSubmit={submit} className="space-y-4">
          <div><label className="label">Full name</label><input className="field" value={fullName} onChange={e => setFullName(e.target.value)} /></div>
          <div><label className="label">Email</label><input className="field" type="email" value={email} onChange={e => setEmail(e.target.value)} required /></div>
          <div><label className="label">Password</label><input className="field" type="password" minLength={8} value={password} onChange={e => setPassword(e.target.value)} required /></div>
          <button className="btn primary w-full" disabled={busy}>{busy ? "Creating..." : "Create account"}</button>
        </form>
        <p className="text-sm muted mt-5 text-center">Already registered? <Link className="font-bold text-[var(--blue)]" href="/login">Sign in</Link></p>
      </div>
    </main>
  );
}
