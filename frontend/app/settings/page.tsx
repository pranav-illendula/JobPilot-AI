"use client";

import { useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { api } from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import { useRouter } from "next/navigation";

export default function SettingsPage(){
  const [prefs,setPrefs]=useState<any>(null);
  const [keys,setKeys]=useState<any[]>([]);
  const [provider,setProvider]=useState("gemini");
  const [key,setKey]=useState("");
  const [error,setError]=useState("");
  const [saved,setSaved]=useState("");
  const {user,logout}=useAuth();
  const router=useRouter();
  async function load(){try{const [p,k]=await Promise.all([api<any>("/api/v1/notifications/preferences"),api<any>("/api/v1/settings/api-keys")]);setPrefs(p);setKeys(k.keys||[])}catch(e){setError(e instanceof Error?e.message:"Could not load settings")}}
  useEffect(()=>{load()},[]);
  async function savePrefs(){setError("");try{await api("/api/v1/notifications/preferences",{method:"PUT",body:JSON.stringify(prefs)});setSaved("Preferences saved.");}catch(e){setError(e instanceof Error?e.message:"Could not save preferences")}}
  async function saveKey(){setError("");try{await api("/api/v1/settings/api-keys",{method:"PUT",body:JSON.stringify({provider,api_key:key,use_for_tailoring:true})});setKey("");await load();setSaved("API key saved securely.");}catch(e){setError(e instanceof Error?e.message:"Could not save API key")}}
  async function deleteKey(p:string){await api(`/api/v1/settings/api-keys/${p}`,{method:"DELETE"});await load()}
  async function deleteAccount(){if(!confirm("Delete the account and all candidate data permanently?"))return;const confirm_phrase=user?.oauth_provider?"DELETE":undefined;try{await api("/api/v1/auth/delete-account",{method:"DELETE",body:JSON.stringify({confirm:true,password:null,confirm_phrase})});await logout();router.replace("/register")}catch(e){setError(e instanceof Error?e.message:"Account deletion failed")}}
  if(!prefs)return <AppShell><div className="muted">Loading settings...</div></AppShell>;
  return <AppShell>
    <div className="mb-8 border-b border-[var(--line)] pb-6"><div className="eyebrow">Workspace controls</div><h1 className="display mt-2 text-5xl">Settings</h1></div>
    {error&&<div className="toast-error mb-4">{error}</div>} {saved&&<div className="mb-4 rounded-lg border border-green-200 bg-green-50 p-3 text-sm text-green-800">{saved}</div>}
    <div className="grid xl:grid-cols-2 gap-5">
      <section className="card p-5"><h2 className="font-black mb-4">Notification preferences</h2><div className="grid sm:grid-cols-2 gap-3">{[
        ["daily_discovery_freq","Daily discovery","daily","weekly","off"],["weekly_summary_freq","Weekly summary","weekly","off"],["high_match_freq","High match","realtime","daily","weekly","off"],["deadline_reminder_freq","Deadline reminder","daily","off"],["application_followup_freq","Application follow-up","daily","weekly","off"]
      ].map(([name,label,...options])=><div key={name as string}><label className="label">{label as string}</label><select className="field" value={prefs[name as string]} onChange={e=>setPrefs({...prefs,[name as string]:e.target.value})}>{(options as string[]).map(o=><option key={o}>{o}</option>)}</select></div>)}</div><label className="flex gap-2 text-sm mt-4"><input type="checkbox" checked={prefs.email_enabled} onChange={e=>setPrefs({...prefs,email_enabled:e.target.checked})}/>Enable SMTP email notifications</label><button className="btn primary mt-5" onClick={savePrefs}>Save preferences</button></section>
      <section className="card p-5"><h2 className="font-black mb-4">BYOK API keys</h2><p className="text-xs muted mb-4">Keys are Fernet-encrypted and only used after you choose external LLM tailoring.</p><div className="grid sm:grid-cols-[1fr_2fr] gap-3"><select className="field" value={provider} onChange={e=>setProvider(e.target.value)}><option value="gemini">Gemini</option><option value="openai">OpenAI</option><option value="anthropic">Anthropic</option></select><input className="field" type="password" placeholder="Provider API key" value={key} onChange={e=>setKey(e.target.value)}/></div><button className="btn primary mt-3" onClick={saveKey}>Save key</button><div className="mt-5 space-y-2">{keys.map(k=><div className="flex justify-between items-center border border-[var(--line)] rounded-lg p-3" key={k.id}><div><b>{k.provider}</b><div className="text-xs muted">{k.key_hint}</div></div><button className="btn danger" onClick={()=>deleteKey(k.provider)}>Delete</button></div>)}</div></section>
    </div>
    <section className="card p-5 mt-5 border-red-200"><h2 className="font-black text-red-700">Danger zone</h2><p className="text-sm muted mt-1 mb-4">Permanent deletion removes the account, database records, uploaded resumes, and tailored exports.</p><button className="btn danger" onClick={deleteAccount}>Delete account</button></section>
  </AppShell>
}
