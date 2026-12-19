"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useAuth } from "@/components/auth-provider";

const domains = ["Software Development/SDE","Frontend","Backend","Full Stack","Mobile","AI/ML","GenAI/LLM/AI Agents","Data Science","Data Engineering","Cloud/DevOps/SRE","Cybersecurity","Blockchain/Web3","Embedded Systems/IoT","Game Development","QA/Automation Testing","Research/R&D","Other"];
const titles = ["Opportunity type","Professional status","Employment preference","Location and work mode","Compensation","Technical domains","Technical skills","Education","Practical experience","Preferred level","Availability","Internship duration","Organization preferences","Job sources","Additional preferences"];

export default function OnboardingPage() {
  const [step, setStep] = useState(1);
  const [answers, setAnswers] = useState<Record<string, any>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const { refreshUser } = useAuth();

  useEffect(() => {
    api<any>("/api/v1/onboarding").then(state => {
      setAnswers(state.answers || {});
      setStep(state.current_step || 1);
      if (state.is_completed) router.replace("/dashboard");
    }).catch(e => setError(e.message));
  }, [router]);

  function set(name: string, value: any) { setAnswers(prev => ({ ...prev, [name]: value })); }
  function toggle(name: string, value: string) {
    setAnswers(prev => {
      const list = Array.isArray(prev[name]) ? prev[name] : [];
      return { ...prev, [name]: list.includes(value) ? list.filter((item:string) => item !== value) : [...list, value] };
    });
  }

  async function save() {
    setBusy(true); setError("");
    try {
      await api("/api/v1/onboarding", { method:"PUT", body: JSON.stringify({ ...answers, complete:false, current_step:step }) });
    } catch(e) { setError(e instanceof Error ? e.message : "Could not save"); }
    finally { setBusy(false); }
  }

  async function finish() {
    setBusy(true); setError("");
    try {
      const skills = (answers.skillText || "").split(",").map((name:string)=>name.trim()).filter(Boolean).map((name:string)=>({name,proficiency:"Intermediate",category:"other",source:"onboarding"}));
      const education = answers.qualification || answers.institution ? [{highest_qualification:answers.qualification || "",degree:"",specialization:"",institution:answers.institution || "",graduation_year:answers.graduation_year || null,current_academic_year:null,gpa_or_percentage:null,gpa_scale:null,is_primary:true}] : [];
      await api("/api/v1/onboarding", { method:"PUT", body: JSON.stringify({ ...answers, skills, education, complete:true, current_step:15 }) });
      await refreshUser();
      router.replace("/dashboard");
    } catch(e) { setError(e instanceof Error ? e.message : "Please review the required fields"); }
    finally { setBusy(false); }
  }

  const showInternship = (answers.opportunity_types || []).some((x:string) => ["Internship","Apprenticeship"].includes(x));

  return (
    <main className="min-h-screen p-5 md:p-10">
      <div className="max-w-3xl mx-auto">
        <div className="flex items-center justify-between mb-5"><div><div className="text-sm font-bold text-[var(--blue)]">Candidate setup</div><h1 className="text-2xl font-black mt-1">{titles[step-1]}</h1></div><div className="pill">{step}/15</div></div>
        <div className="h-2 rounded-full bg-[#e7ebf4] mb-6 overflow-hidden"><div className="h-full bg-[var(--blue)] transition-all" style={{width:`${step/15*100}%`}} /></div>
        <div className="card p-6">
          {error && <div className="toast-error mb-5">{error}</div>}
          {step === 1 && <Choice name="opportunity_types" choices={["Internship","Full-time","Part-time","Contract/Freelance","Apprenticeship","Graduate trainee"]} answers={answers} toggle={toggle} />}
          {step === 2 && <><Choice name="current_status" choices={["Student","Recent graduate","Fresher","Working professional","Career switcher","Unemployed/Job seeker"]} answers={answers} toggle={(n,v)=>set(n,v)} single /><div className="grid sm:grid-cols-2 gap-4 mt-4"><div><label className="label">Experience years</label><input className="field" type="number" min="0" value={answers.experience_years || ""} onChange={e=>set("experience_years",Number(e.target.value))}/></div><div><label className="label">Experience months</label><input className="field" type="number" min="0" max="11" value={answers.experience_months || ""} onChange={e=>set("experience_months",Number(e.target.value))}/></div></div></>}
          {step === 3 && <Choice name="employment_preference" choices={["Full-time","Part-time","Both","Flexible"]} answers={answers} toggle={(n,v)=>set(n,v)} single />}
          {step === 4 && <><Choice name="work_modes" choices={["Remote","Hybrid","On-site","All"]} answers={answers} toggle={toggle}/><div className="grid sm:grid-cols-2 gap-4 mt-4"><div><label className="label">Country</label><input className="field" value={answers.country || ""} onChange={e=>set("country",e.target.value)}/></div><div><label className="label">City</label><input className="field" value={answers.city || ""} onChange={e=>set("city",e.target.value)}/></div></div></>}
          {step === 5 && <div className="grid sm:grid-cols-3 gap-4"><div><label className="label">Currency</label><input className="field" value={answers.compensation?.currency || "USD"} onChange={e=>set("compensation",{...(answers.compensation||{}),currency:e.target.value})}/></div><div><label className="label">Minimum</label><input className="field" type="number" value={answers.compensation?.min_amount || ""} onChange={e=>set("compensation",{...(answers.compensation||{}),min_amount:Number(e.target.value)})}/></div><div><label className="label">Unit</label><select className="field" value={answers.compensation?.unit || "annual"} onChange={e=>set("compensation",{...(answers.compensation||{}),unit:e.target.value})}><option>annual</option><option>monthly</option><option>hourly</option><option>monthly_stipend</option><option>project</option></select></div></div>}
          {step === 6 && <Choice name="primary_domains" choices={domains} answers={answers} toggle={toggle} />}
          {step === 7 && <><label className="label">Skills (comma separated)</label><input className="field" value={answers.skillText || ""} onChange={e=>set("skillText",e.target.value)} placeholder="Python, React, SQL"/><p className="text-xs muted mt-2">Proficiency defaults to Intermediate.</p></>}
          {step === 8 && <><label className="label">Highest qualification</label><input className="field" value={answers.qualification || ""} onChange={e=>set("qualification",e.target.value)} placeholder="B.Tech"/><div className="grid sm:grid-cols-2 gap-4 mt-4"><div><label className="label">Institution</label><input className="field" value={answers.institution || ""} onChange={e=>set("institution",e.target.value)}/></div><div><label className="label">Graduation year</label><input className="field" type="number" value={answers.graduation_year || ""} onChange={e=>set("graduation_year",Number(e.target.value))}/></div></div></>}
          {step === 9 && <div className="grid sm:grid-cols-2 gap-4"><div><label className="label">GitHub URL</label><input className="field" value={answers.github_url || ""} onChange={e=>set("github_url",e.target.value)}/></div><div><label className="label">LinkedIn URL</label><input className="field" value={answers.linkedin_url || ""} onChange={e=>set("linkedin_url",e.target.value)}/></div><div><label className="label">Portfolio URL</label><input className="field" value={answers.portfolio_url || ""} onChange={e=>set("portfolio_url",e.target.value)}/></div></div>}
          {step === 10 && <Choice name="preferred_opportunity_level" choices={["Entry-level","Fresher","Junior","Mid-level","Senior","Lead/Principal","No preference"]} answers={answers} toggle={(n,v)=>set(n,v)} single />}
          {step === 11 && <><Choice name="availability" choices={["Immediately","Within 15 days","Within 30 days","Within 60 days","Within 2–3 months","Custom date"]} answers={answers} toggle={(n,v)=>set(n,v)} single /><div className="mt-4"><label className="label">Custom availability date</label><input className="field" type="date" value={answers.availability_custom_date || ""} onChange={e=>set("availability_custom_date",e.target.value)}/></div></>}
          {step === 12 && (showInternship ? <Choice name="internship_durations" choices={["1 month","2–3 months","4–6 months","6–12 months",">12 months","Flexible"]} answers={answers} toggle={toggle}/> : <div className="rounded-lg bg-[#f5f7fb] p-5 muted">No internship or apprenticeship selected, so this step is not required.</div>)}
          {step === 13 && <Choice name="organization_preferences" choices={["Startups","MNCs","Product-based","Service-based","Government organizations","Research labs","Universities","Non-profits","No preference"]} answers={answers} toggle={toggle}/>}
          {step === 14 && <Choice name="preferred_sources" choices={["Official company career pages","LinkedIn","Internshala","Wellfound","Indeed","Naukri","Glassdoor","Government portals","University/research portals","Other verified sources"]} answers={answers} toggle={toggle}/>}
          {step === 15 && <Choice name="additional_flags" choices={["Fresher-friendly","No formal experience required","Skill gaps acceptable","Paid only","Unpaid acceptable","Visa sponsorship","Mentorship opportunities","Research-oriented opportunities","Flexible hours","Strong learning environment"]} answers={answers} toggle={toggle}/>}
          <div className="flex justify-between mt-7 pt-5 border-t border-[var(--line)]">
            <button className="btn" disabled={step===1} onClick={()=>setStep(s=>s-1)}>Back</button>
            <div className="flex gap-2"><button className="btn" disabled={busy} onClick={save}>Save draft</button>{step<15 ? <button className="btn primary" onClick={()=>setStep(s=>s+1)}>Continue</button> : <button className="btn primary" disabled={busy} onClick={finish}>{busy?"Completing...":"Complete setup"}</button>}</div>
          </div>
        </div>
      </div>
    </main>
  );
}

function Choice({name,choices,answers,toggle,single=false}:{name:string;choices:string[];answers:Record<string,any>;toggle:(name:string,value:string)=>void;single?:boolean}) {
  const selected = answers[name];
  return <div className="grid sm:grid-cols-2 gap-3">{choices.map(choice => {
    const active = single ? selected === choice : Array.isArray(selected) && selected.includes(choice);
    return <button key={choice} type="button" onClick={()=>toggle(name,choice)} className={`rounded-xl border p-3 text-left text-sm font-bold ${active?"border-[var(--blue)] bg-[#edf2ff] text-[var(--blue)]":"border-[var(--line)] bg-white"}`}>{choice}</button>;
  })}</div>;
}
