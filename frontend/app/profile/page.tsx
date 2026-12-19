"use client";

import { useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { api } from "@/lib/api";

export default function ProfilePage() {
  const [profile, setProfile] = useState<any>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => { api<any>("/api/v1/profile").then(setProfile).catch(e=>setError(e.message)); }, []);
  async function save() {
    setError(""); setSaved(false);
    try {
      await api("/api/v1/profile",{method:"PUT",body:JSON.stringify({
        profile:{full_name:profile.full_name,headline:profile.profile.headline,current_status:profile.profile.current_status,country:profile.profile.country,city:profile.profile.city,github_url:profile.profile.github_url,linkedin_url:profile.profile.linkedin_url,portfolio_url:profile.profile.portfolio_url,website_url:profile.profile.website_url,availability:profile.profile.availability},
      })});
      setSaved(true);
    } catch(e) { setError(e instanceof Error ? e.message : "Save failed"); }
  }
  function setCore(name:string,value:any){setProfile((p:any)=>({...p,profile:{...p.profile,[name]:value}}));}
  if (!profile) return <AppShell><div className="muted">Loading profile...</div></AppShell>;
  return (
    <AppShell>
      <div className="flex justify-between items-end mb-8 border-b border-[var(--line)] pb-6"><div><div className="eyebrow">Candidate record</div><h1 className="display mt-2 text-5xl">Profile</h1></div><button className="btn accent" onClick={save}>Save changes</button></div>
      {error && <div className="toast-error mb-5">{error}</div>}
      {saved && <div className="mb-5 rounded-lg border border-green-200 bg-green-50 p-3 text-green-800 text-sm">Profile saved.</div>}
      <div className="card p-6 grid md:grid-cols-2 gap-5">
        <div><label className="label">Full name</label><input className="field" value={profile.full_name || ""} onChange={e=>setProfile((p:any)=>({...p,full_name:e.target.value}))}/></div>
        <div><label className="label">Headline</label><input className="field" value={profile.profile.headline || ""} onChange={e=>setCore("headline",e.target.value)}/></div>
        <div><label className="label">Current status</label><input className="field" value={profile.profile.current_status || ""} onChange={e=>setCore("current_status",e.target.value)}/></div>
        <div><label className="label">Availability</label><input className="field" value={profile.profile.availability || ""} onChange={e=>setCore("availability",e.target.value)}/></div>
        <div><label className="label">Country</label><input className="field" value={profile.profile.country || ""} onChange={e=>setCore("country",e.target.value)}/></div>
        <div><label className="label">City</label><input className="field" value={profile.profile.city || ""} onChange={e=>setCore("city",e.target.value)}/></div>
        {["github_url","linkedin_url","portfolio_url","website_url"].map(name => <div key={name}><label className="label">{name.replace("_url","").replace(/^\w/,c=>c.toUpperCase())} URL</label><input className="field" value={profile.profile[name] || ""} onChange={e=>setCore(name,e.target.value)}/></div>)}
      </div>
    </AppShell>
  );
}
