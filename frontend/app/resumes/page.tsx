"use client";

import { useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { api, API_BASE, getToken } from "@/lib/api";

export default function ResumesPage(){
  const [resumes,setResumes]=useState<any[]>([]);
  const [tailored,setTailored]=useState<any[]>([]);
  const [jobs,setJobs]=useState<any[]>([]);
  const [selected,setSelected]=useState("");
  const [jobId,setJobId]=useState("");
  const [mode,setMode]=useState("local");
  const [provider,setProvider]=useState("gemini");
  const [consent,setConsent]=useState(false);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);

  async function load(){
    try{
      const [r,t,j]=await Promise.all([api<any>("/api/v1/resumes"),api<any[]>("/api/v1/resumes/tailored"),api<any>("/api/v1/jobs?page_size=20")]);
      setResumes(r.resumes||[]);setTailored(t||[]);setJobs(j.items||[]);
      if(r.resumes?.length&&!selected)setSelected(r.resumes[0].id);
      if(j.items?.length&&!jobId)setJobId(j.items[0].id);
    }catch(e){setError(e instanceof Error?e.message:"Could not load resume workspace")}
  }
  useEffect(()=>{load()},[]);

  async function upload(file:File){
    if(!consent){setError("Resume upload requires explicit consent.");return}
    setBusy(true);setError("");
    const form=new FormData();form.set("consent_accepted","true");form.set("file",file);
    try{await api("/api/v1/resumes/upload",{method:"POST",body:form});await load()}catch(e){setError(e instanceof Error?e.message:"Upload failed")}finally{setBusy(false)}
  }
  async function tailor(){
    if(!selected||!jobId){setError("Select a resume and job.");return}
    setBusy(true);setError("");
    try{await api(`/api/v1/resumes/${selected}/tailor`,{method:"POST",body:JSON.stringify({job_id:jobId,mode,provider:mode==="external_llm"?provider:null})});await load()}catch(e){setError(e instanceof Error?e.message:"Tailoring failed")}finally{setBusy(false)}
  }
  async function review(id:string,action:"approve"|"reject"){
    await api(`/api/v1/resumes/tailored/${id}/review`,{method:"POST",body:JSON.stringify({action})});await load();
  }
  async function download(id:string,format:"pdf"|"docx"){
    const token=getToken();
    const response=await fetch(`${API_BASE}/api/v1/resumes/tailored/${id}/download?format=${format}`,{headers:token?{Authorization:`Bearer ${token}`}:{}});
    if(!response.ok){setError(`Download failed (${response.status})`);return}
    const blob=await response.blob();
    const url=URL.createObjectURL(blob);
    const link=document.createElement("a");
    link.href=url;link.download=`tailored-resume.${format}`;
    document.body.appendChild(link);link.click();link.remove();URL.revokeObjectURL(url);
  }
  return <AppShell>
    <div className="mb-8 border-b border-[var(--line)] pb-6"><div className="eyebrow">Evidence-led review</div><h1 className="display mt-2 text-5xl">Resume desk</h1><p className="muted mt-3 text-sm">Upload, compare, tailor, and approve without invented claims.</p></div>
    {error&&<div className="toast-error mb-5">{error}</div>}
    <div className="grid xl:grid-cols-[1fr_1fr] gap-5">
      <section className="card p-5">
        <h2 className="font-black mb-4">1. Upload resume</h2>
        <label className="flex gap-2 text-sm mb-4"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)} /><span>I consent to parsing and storing this resume for JobPilot matching and tailoring.</span></label>
        <input className="field" type="file" accept=".pdf,.docx" disabled={busy} onChange={e=>{const file=e.target.files?.[0];if(file)upload(file)}}/>
        <div className="mt-5 space-y-2">{resumes.map(r=><button key={r.id} className={`w-full text-left rounded-lg border p-3 ${selected===r.id?"border-[var(--blue)] bg-[#edf2ff]":"border-[var(--line)]"}`} onClick={()=>setSelected(r.id)}><b>{r.original_filename}</b><div className="text-xs muted mt-1">{r.file_type} · {Math.round(r.file_size_bytes/1024)} KB</div></button>)}</div>
      </section>
      <section className="card p-5">
        <h2 className="font-black mb-4">2. Tailor for a job</h2>
        <div className="grid gap-3"><div><label className="label">Resume</label><select className="field" value={selected} onChange={e=>setSelected(e.target.value)}><option value="">Select resume</option>{resumes.map(r=><option key={r.id} value={r.id}>{r.original_filename}</option>)}</select></div><div><label className="label">Job</label><select className="field" value={jobId} onChange={e=>setJobId(e.target.value)}><option value="">Select job</option>{jobs.map(j=><option key={j.id} value={j.id}>{j.title} · {j.company_name}</option>)}</select></div><div><label className="label">Generation mode</label><select className="field" value={mode} onChange={e=>setMode(e.target.value)}><option value="local">Local free RAG</option><option value="external_llm">Optional BYOK external LLM</option></select></div>{mode==="external_llm"&&<div><label className="label">Provider</label><select className="field" value={provider} onChange={e=>setProvider(e.target.value)}><option value="gemini">Gemini</option><option value="openai">OpenAI</option><option value="anthropic">Anthropic</option></select></div>}<button className="btn primary" disabled={busy} onClick={tailor}>{busy?"Tailoring...":"Generate review draft"}</button></div>
      </section>
    </div>
    <section className="mt-5"><h2 className="font-black mb-3">3. Review drafts</h2>{tailored.length===0?<div className="card p-6 text-sm muted">No tailored drafts yet.</div>:<div className="grid lg:grid-cols-2 gap-4">{tailored.map(t=><article className="card p-5" key={t.id}>
      <div className="flex justify-between"><div><b>{t.generation_mode}</b><p className="text-xs muted mt-1">Truthfulness verified: {String(t.truthfulness_verified)}</p></div><span className="pill">{t.review_status}</span></div>
      <pre className="mt-4 max-h-64 overflow-auto rounded-lg bg-[#f7f8fb] p-3 text-xs whitespace-pre-wrap">{JSON.stringify(t.tailored_content,null,2)}</pre>
      {t.review_status==="pending_review"&&<div className="flex gap-2 mt-4"><button className="btn primary" onClick={()=>review(t.id,"approve")}>Approve</button><button className="btn danger" onClick={()=>review(t.id,"reject")}>Reject</button></div>}
      {t.review_status==="approved"&&<div className="flex gap-2 mt-4"><button className="btn" onClick={()=>download(t.id,"pdf")}>Download PDF</button><button className="btn" onClick={()=>download(t.id,"docx")}>Download DOCX</button></div>}
    </article>)}</div>}</section>
  </AppShell>
}
