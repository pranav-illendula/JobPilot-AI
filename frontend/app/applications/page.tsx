"use client";

import { useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { api } from "@/lib/api";

const statuses=["Saved","Interested","Applied","Assessment","Interview","Offer","Rejected","Withdrawn"];

export default function ApplicationsPage(){
  const [items,setItems]=useState<any[]>([]);
  const [error,setError]=useState("");
  async function load(){try{const data=await api<any>("/api/v1/applications");setItems(data.items||[])}catch(e){setError(e instanceof Error?e.message:"Could not load applications")}}
  useEffect(()=>{load()},[]);
  async function update(id:string,status:string){await api(`/api/v1/applications/${id}`,{method:"PATCH",body:JSON.stringify({status})});load()}
  async function remove(id:string){await api(`/api/v1/applications/${id}`,{method:"DELETE"});load()}
  return <AppShell>
    <div className="mb-8 border-b border-[var(--line)] pb-6"><div className="eyebrow">Manual candidate log</div><h1 className="display mt-2 text-5xl">Applications</h1><p className="muted mt-3 text-sm">Track each move yourself. JobPilot never submits an application.</p></div>
    {error&&<div className="toast-error mb-4">{error}</div>}
    {items.length===0?<div className="card p-8 text-center muted">No applications tracked yet.</div>:<div className="grid xl:grid-cols-2 gap-4">{items.map(app=><article className="card p-5" key={app.id}>
      <div className="flex justify-between gap-3"><div><h2 className="font-black">{app.job_title}</h2><p className="text-sm muted mt-1">{app.company_name} · {app.location}</p></div>{app.overall_score!=null&&<span className="pill h-fit">{Math.round(app.overall_score)}% · {app.match_band}</span>}</div>
      <div className="grid sm:grid-cols-2 gap-3 mt-5"><div><label className="label">Status</label><select className="field" value={app.status} onChange={e=>update(app.id,e.target.value)}>{statuses.map(s=><option key={s}>{s}</option>)}</select></div><div><label className="label">Notes</label><input className="field" defaultValue={app.notes||""} onBlur={async e=>{await api(`/api/v1/applications/${app.id}`,{method:"PATCH",body:JSON.stringify({notes:e.target.value})});load()}}/></div></div>
      {app.original_application_url&&<a className="btn mt-4" href={app.original_application_url} target="_blank" rel="noreferrer">Open company application</a>}<button className="btn danger mt-4 ml-2" onClick={()=>remove(app.id)}>Remove</button>
    </article>)}</div>}
  </AppShell>
}
