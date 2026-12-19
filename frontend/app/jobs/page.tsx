"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/app-shell";
import { api } from "@/lib/api";

export default function JobsPage() {
  const [data,setData]=useState<any>(null);
  const [filters,setFilters]=useState<Record<string,string>>({sort_by:"highest_match",page:"1",page_size:"20"});
  const [error,setError]=useState("");
  async function load(extra:Record<string,string>={}){
    setError("");
    const merged={...filters,...extra};
    setFilters(merged);
    const params=new URLSearchParams();
    Object.entries(merged).forEach(([k,v])=>{if(v)params.set(k,v)});
    try {setData(await api<any>(`/api/v1/jobs?${params}`));} catch(e){setError(e instanceof Error?e.message:"Could not load jobs")}
  }
  useEffect(()=>{load()},[]);
  async function save(jobId:string){
    await api(`/api/v1/jobs/${jobId}/save`,{method:"POST"});
    load();
  }
  async function dismiss(jobId:string){
    await api(`/api/v1/jobs/${jobId}/dismiss`,{method:"POST"});
    load();
  }
  return <AppShell>
    <div className="mb-6 flex items-end justify-between border-b border-[var(--line)] pb-6"><div><div className="eyebrow">Live opportunity desk</div><h1 className="display mt-2 text-5xl">Opportunities</h1></div>{data&&<div className="hidden sm:block text-right"><div className="display text-4xl">{data.total}</div><div className="text-xs font-bold muted">roles in view</div></div>}</div>
    {error&&<div className="toast-error mb-4">{error}</div>}
    <div className="card p-4 mb-5 grid md:grid-cols-4 gap-3">
      <input className="field" placeholder="Search title or company" value={filters.search||""} onChange={e=>setFilters({...filters,search:e.target.value})}/>
      <select className="field" value={filters.sort_by||"highest_match"} onChange={e=>load({...filters,sort_by:e.target.value})}><option value="highest_match">Highest match</option><option value="latest_posted">Latest posted</option><option value="closest_deadline">Closest deadline</option><option value="highest_compensation">Highest compensation</option></select>
      <select className="field" value={filters.work_mode||""} onChange={e=>load({...filters,work_mode:e.target.value})}><option value="">Any work mode</option><option>Remote</option><option>Hybrid</option><option>On-site</option></select>
      <select className="field" value={filters.band||""} onChange={e=>load({...filters,band:e.target.value})}><option value="">Any match band</option><option>Excellent</option><option>Strong</option><option>Stretch</option><option>Low</option></select>
      <input className="field" placeholder="Location" value={filters.location||""} onChange={e=>setFilters({...filters,location:e.target.value})}/>
      <input className="field" placeholder="Domain" value={filters.domain||""} onChange={e=>setFilters({...filters,domain:e.target.value})}/>
      <input className="field" type="number" min="0" max="100" placeholder="Minimum match %" value={filters.match_score_min||""} onChange={e=>setFilters({...filters,match_score_min:e.target.value})}/>
      <button className="btn primary" onClick={()=>load()}>Apply filters</button>
    </div>
    {!data ? <div className="muted">Loading opportunities...</div> : data.items.length===0 ? <div className="card p-8 text-center muted">No matching jobs found. Widen a filter or update your profile.</div> : <div className="grid lg:grid-cols-2 gap-4">
      {data.items.map((job:any)=><article key={job.id} className="card overflow-hidden p-0">
        <div className="flex justify-between gap-3 border-b border-[var(--line)] p-5"><div><h2 className="display text-[29px]">{job.title}</h2><p className="text-sm muted mt-2">{job.company_name} · {job.location}</p></div><div className="text-right"><div className="display text-4xl text-[var(--blue)]">{job.overall_score}</div><div className="text-[10px] font-black uppercase text-[var(--muted)]">{job.match_band}</div></div></div>
        <div className="p-5">
        <div className="flex flex-wrap gap-2 mt-4 text-xs"><span className="pill">{job.opportunity_type}</span><span className="pill">{job.work_mode}</span><span className="pill">{job.technical_domain}</span></div>
        <p className="text-sm mt-4">{job.compensation_text}</p>
        <div className="flex gap-2 mt-5"><Link className="btn primary" href={`/jobs/${job.id}`}>View match</Link><button className="btn" onClick={()=>save(job.id)}>{job.is_saved?"Saved":"Save"}</button><button className="btn" onClick={()=>dismiss(job.id)}>Dismiss</button></div>
        </div>
      </article>)}
    </div>}
  </AppShell>
}
