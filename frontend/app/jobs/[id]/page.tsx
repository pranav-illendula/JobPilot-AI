"use client";

import { useEffect, useState } from "react";
import { Suspense } from "react";
import { useParams, useRouter } from "next/navigation";
import { AppShell } from "@/components/app-shell";
import { api } from "@/lib/api";

function JobDetailContent() {
  const params=useParams<{id:string}>(); const router=useRouter();
  const [job,setJob]=useState<any>(null); const [error,setError]=useState("");
  async function load(){try{setJob(await api<any>(`/api/v1/jobs/${params.id}`));}catch(e){setError(e instanceof Error?e.message:"Could not load job")}}
  useEffect(()=>{load()},[params.id]);
  async function save(){await api(`/api/v1/jobs/${params.id}/save`,{method:"POST"});load()}
  async function createApp(){await api("/api/v1/applications",{method:"POST",body:JSON.stringify({job_id:params.id,status:"Interested",notes:""})});router.push("/applications")}
  if(!job&&!error)return <AppShell><div className="muted">Loading match details...</div></AppShell>;
  if(error)return <AppShell><div className="toast-error">{error}</div></AppShell>;
  const match=job.match_breakdown || {};
  return <AppShell>
    <button className="btn mb-6" onClick={()=>router.push("/jobs")}>← Back to opportunities</button>
    <div className="grid lg:grid-cols-[1fr_340px] gap-5">
      <div className="card p-6"><h1 className="text-2xl font-black">{job.title}</h1><p className="muted mt-1">{job.company_name} · {job.location} · {job.work_mode}</p>
        <div className="flex flex-wrap gap-2 mt-4"><span className="pill">{job.overall_score}% {job.match_band}</span><span className="pill">{job.hard_eligibility_passed?"Eligible":"Ineligible"}</span><span className="pill">{job.opportunity_type}</span></div>
        <h2 className="font-black mt-6 mb-2">Job description</h2><p className="text-sm whitespace-pre-wrap leading-7 muted">{job.description}</p>
        <h2 className="font-black mt-6 mb-3">Skills</h2><div className="flex flex-wrap gap-2">{job.skills.map((s:any)=><span key={s.name} className="pill">{s.name} · {s.requirement_type}</span>)}</div>
      </div>
      <aside className="space-y-4">
        <div className="card p-5"><div className="text-4xl font-black text-[var(--blue)]">{match.overall_score || job.overall_score}%</div><p className="text-sm muted mt-1">{match.match_band || job.match_band} match</p><button className="btn primary w-full mt-5" onClick={save}>{job.is_saved?"Saved":"Save job"}</button>{job.original_application_url&&<a className="btn w-full mt-2" href={job.original_application_url} target="_blank" rel="noreferrer">Open original listing</a>}<button className="btn w-full mt-2" onClick={createApp}>Track application</button></div>
        <div className="card p-5"><h2 className="font-black mb-3">8-part breakdown</h2>
          {Object.entries(match.component_scores||{}).map(([name,value]:any)=><div key={name} className="mb-3"><div className="flex justify-between text-xs font-bold"><span>{name.replaceAll("_"," ")}</span><span>{typeof value==="number"?value.toFixed(1):value}</span></div><div className="h-2 bg-[#edf0f6] rounded-full mt-1"><div className="h-full bg-[var(--blue)] rounded-full" style={{width:`${Math.max(0,Math.min(100,Number(value)||0))}%`}}/></div></div>)}
        </div>
        {match.explanation_fields&&<div className="card p-5 text-sm space-y-3">{Object.entries(match.explanation_fields).map(([name,value]:any)=><div key={name}><b>{name.replaceAll("_"," ")}</b><p className="muted mt-1">{typeof value==="string"?value:JSON.stringify(value)}</p></div>)}</div>}
      </aside>
    </div>
  </AppShell>
}

export default function JobDetailPage() {
  return <Suspense fallback={<div className="min-h-screen grid place-items-center">Loading job...</div>}><JobDetailContent /></Suspense>;
}
