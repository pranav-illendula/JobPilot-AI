"use client";

import { useEffect, useId, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useAuth } from "@/components/auth-provider";

const domains = ["Software Development/SDE","Frontend","Backend","Full Stack","Mobile","AI/ML","GenAI/LLM/AI Agents","Data Science","Data Engineering","Cloud/DevOps/SRE","Cybersecurity","Blockchain/Web3","Embedded Systems/IoT","Game Development","QA/Automation Testing","Research/R&D","Other"];
const titles = ["Opportunity type","Professional status","Employment preference","Location and work mode","Compensation","Technical domains","Technical skills","Education","Practical experience","Preferred level","Availability","Internship duration","Organization preferences","Job sources","Additional preferences"];
const currencies = [
  ["INR", "Indian Rupee"], ["USD", "US Dollar"], ["EUR", "Euro"], ["GBP", "British Pound"],
  ["CAD", "Canadian Dollar"], ["AUD", "Australian Dollar"], ["SGD", "Singapore Dollar"],
  ["AED", "UAE Dirham"], ["JPY", "Japanese Yen"], ["CNY", "Chinese Yuan"],
];
const countryCurrency: Record<string,string> = {
  India:"INR", "United States":"USD", "United Kingdom":"GBP", Canada:"CAD", Australia:"AUD",
  Singapore:"SGD", "United Arab Emirates":"AED", Japan:"JPY", China:"CNY",
};

type SkillEntry = { name:string; proficiency:string; category:string; source:string };
type EducationEntry = {
  highest_qualification:string;
  degree:string;
  specialization:string;
  institution:string;
  graduation_year:number|null;
  current_academic_year:string|null;
  gpa_or_percentage:number|null;
  gpa_scale:number|null;
  is_primary:boolean;
};
type CompensationEntry = { currency?:string; min_amount?:number|null; preferred_amount?:number|null; unit?:string; negotiable?:boolean; by_type?:Record<string,unknown> };
type OnboardingAnswers = {
  [key:string]:unknown;
  opportunity_types?:string[];
  current_status?:string;
  experience_years?:number|null;
  experience_months?:number|null;
  employment_preference?:string;
  work_modes?:string[];
  country?:string;
  city?:string;
  compensation?:CompensationEntry;
  primary_domains?:string[];
  skills?:SkillEntry[];
  education?:EducationEntry[];
  resume_filename?:string;
  preferred_opportunity_level?:string;
  availability?:string;
  availability_custom_date?:string;
  internship_durations?:string[];
  organization_preferences?:string[];
  preferred_sources?:string[];
  additional_flags?:string[];
  github_url?:string;
  linkedin_url?:string;
  website_url?:string;
};
type OnboardingState = { answers?:OnboardingAnswers; current_step?:number; is_completed?:boolean };
type ResumeUpload = {
  original_filename:string;
  extracted_data?:{
    skills?:string[];
    education?:{degree?:string;institution?:string;year?:string}[];
  };
};
type Institution = {name:string;city?:string;state?:string;sources?:{name:string;year:number}[]};

export default function OnboardingPage() {
  const [step, setStep] = useState(1);
  const [answers, setAnswers] = useState<OnboardingAnswers>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [resumeConsent, setResumeConsent] = useState(false);
  const [skillDraft, setSkillDraft] = useState("");
  const [countryOptions, setCountryOptions] = useState<string[]>(["India"]);
  const [cityOptions, setCityOptions] = useState<string[]>([]);
  const [countryQuery, setCountryQuery] = useState("India");
  const [cityQuery, setCityQuery] = useState("");
  const [institutionOptions, setInstitutionOptions] = useState<Institution[]>([]);
  const router = useRouter();
  const { refreshUser } = useAuth();

  useEffect(() => {
    api<OnboardingState>("/api/v1/onboarding").then(state => {
      setAnswers(state.answers || {});
      setStep(state.current_step || 1);
      setCountryQuery(state.answers?.country || "India");
      setCityQuery(state.answers?.city || "");
      if (!state.answers?.country) set("country", "India");
      if (!state.answers?.compensation?.currency) {
        set("compensation", { ...(state.answers?.compensation || {}), currency: "INR" });
      }
      if (state.is_completed) router.replace("/dashboard");
    }).catch(e => setError(e.message));
  }, [router]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const params = new URLSearchParams({ country: answers.country || "India", query: cityQuery });
      api<{countries:string[];cities:string[]}>(`/api/v1/onboarding/options/locations?${params}`)
        .then(options => { setCountryOptions(options.countries); setCityOptions(options.cities); })
        .catch(e => { setCountryOptions(["India"]); setCityOptions([]); setError(e instanceof Error ? e.message : "Could not load location options"); });
    }, 200);
    return () => window.clearTimeout(timer);
  }, [answers.country, cityQuery]);

  useEffect(() => {
    fetch("/data/institutions.json")
      .then(response => response.ok ? response.json() : Promise.reject(new Error("Institution catalogue unavailable")))
      .then(data => setInstitutionOptions(data.institutions || []))
      .catch(() => setInstitutionOptions([]));
  }, []);

  function set(name: string, value: unknown) { setAnswers(prev => ({ ...prev, [name]: value })); }
  function toggle(name: string, value: string) {
    setAnswers(prev => {
      const current = prev[name];
      const list = Array.isArray(current) ? current.filter((item):item is string => typeof item === "string") : [];
      return { ...prev, [name]: list.includes(value) ? list.filter((item:string) => item !== value) : [...list, value] };
    });
  }

  async function uploadResume(file: File) {
    if (!resumeConsent) { setError("Confirm consent before uploading a resume."); return; }
    setUploading(true); setError("");
    const form = new FormData();
    form.set("consent_accepted", "true");
    form.set("file", file);
    try {
      const uploaded = await api<ResumeUpload>("/api/v1/resumes/upload", { method:"POST", body:form });
      const extracted = uploaded.extracted_data || {};
      const skills = (extracted.skills || []).map((name:string) => ({
        name, proficiency:"Intermediate", category:"other", source:"resume",
      }));
      const education = (extracted.education || []).map((item,index) => ({
        highest_qualification:item.degree || "",
        degree:item.degree || "",
        specialization:"",
        institution:item.institution || "",
        graduation_year:Number(item.year) || null,
        current_academic_year:null,
        gpa_or_percentage:null,
        gpa_scale:null,
        is_primary:index===0,
      }));
      setAnswers(prev => ({
        ...prev,
        skills,
        education: education.length ? education : (prev.education || []),
        resume_filename: uploaded.original_filename,
      }));
      setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "Resume could not be parsed"); }
    finally { setUploading(false); }
  }

  function addSkill() {
    const name = skillDraft.trim();
    if (!name) return;
    const existing = answers.skills || [];
    if (!existing.some(skill => skill.name.toLowerCase() === name.toLowerCase())) {
      set("skills", [...existing, {name,proficiency:"Intermediate",category:"other",source:"onboarding"}]);
    }
    setSkillDraft("");
  }

  function addEducation() {
    set("education", [...(answers.education || []), {
      highest_qualification:"",degree:"",specialization:"",institution:"",
      graduation_year:null,current_academic_year:null,gpa_or_percentage:null,gpa_scale:null,is_primary:false,
    }]);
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
      await api("/api/v1/onboarding", { method:"PUT", body: JSON.stringify({ ...answers, skills:answers.skills || [], education:answers.education || [], complete:true, current_step:15 }) });
      await refreshUser();
      router.replace("/dashboard");
    } catch(e) { setError(e instanceof Error ? e.message : "Please review the required fields"); }
    finally { setBusy(false); }
  }

  const showInternship = (answers.opportunity_types || []).some(x => ["Internship","Apprenticeship"].includes(x));
  const isWorkingProfessional = answers.current_status === "Working professional";
  const needsLocation = (answers.work_modes || []).some((mode:string) => mode !== "Remote");

  function chooseStatus(_:string, value:string) {
    setAnswers(prev => {
      const next:OnboardingAnswers = {...prev, current_status:value};
      if (value !== "Working professional") {
        delete next.experience_years;
        delete next.experience_months;
      }
      return next;
    });
  }

  function chooseCountry(value:string) {
    setCountryQuery(value);
    setCityQuery("");
    setAnswers(prev => ({
      ...prev,
      country:value,
      city:"",
      compensation:{...(prev.compensation || {}),currency:countryCurrency[value] || prev.compensation?.currency || "INR"},
    }));
  }

  function updateEducation(index:number, key:keyof EducationEntry, value:string|number|null) {
    const updated=[...(answers.education || [])];
    updated[index]={...updated[index],[key]:value};
    set("education",updated);
  }

  return (
    <main className="min-h-screen p-5 md:p-10">
      <div className="max-w-3xl mx-auto">
        <div className="flex items-end justify-between mb-5"><div><div className="eyebrow">Candidate setup · {String(step).padStart(2,"0")}</div><h1 className="display mt-2 text-5xl">{titles[step-1]}</h1></div><div className="display text-4xl text-[var(--blue)]">{step}<span className="text-base muted">/15</span></div></div>
        <div className="h-1 bg-[#dde3da] mb-6 overflow-hidden"><div className="h-full bg-[var(--lime)] transition-all" style={{width:`${step/15*100}%`}} /></div>
        <div className="card p-6">
          {error && <div className="toast-error mb-5">{error}</div>}
          {step === 1 && <Choice name="opportunity_types" choices={["Internship","Full-time","Part-time","Contract/Freelance","Apprenticeship","Graduate trainee"]} answers={answers} toggle={toggle} />}
          {step === 2 && <><Choice name="current_status" choices={["Student","Recent graduate","Fresher","Working professional","Career switcher"]} answers={answers} toggle={chooseStatus} single />{isWorkingProfessional&&<div className="grid sm:grid-cols-2 gap-4 mt-5 border-l-2 border-[var(--blue)] pl-4"><div><label className="label">Experience years</label><input className="field" type="number" min="0" value={answers.experience_years ?? ""} onChange={e=>set("experience_years",e.target.value===""?null:Number(e.target.value))}/></div><div><label className="label">Experience months</label><input className="field" type="number" min="0" max="11" value={answers.experience_months ?? ""} onChange={e=>set("experience_months",e.target.value===""?null:Number(e.target.value))}/></div></div>}</>}
          {step === 3 && <Choice name="employment_preference" choices={["Full-time","Part-time","Both","Flexible"]} answers={answers} toggle={(n,v)=>set(n,v)} single />}
          {step === 4 && <><Choice name="work_modes" choices={["Remote","Hybrid","On-site","All"]} answers={answers} toggle={toggle}/>{needsLocation&&<div className="mt-5 grid sm:grid-cols-2 gap-4 border-l-2 border-[var(--blue)] pl-4"><div><label className="label">Country</label><SearchSelect value={countryQuery} options={countryOptions} placeholder="Type a country, e.g. India" onQuery={setCountryQuery} onSelect={chooseCountry} /></div><div><label className="label">City or tech hub</label><SearchSelect value={cityQuery} options={cityOptions} placeholder={answers.country==="India"?"Search Indian tech hubs":"Search cities in job listings"} onQuery={value=>{setCityQuery(value);if(value!==answers.city)set("city","")}} onSelect={value=>{setCityQuery(value);set("city",value)}} /></div><p className="sm:col-span-2 text-xs muted">Choose from cities in current listings and the India tech-hub directory.</p></div>}</>}
          {step === 5 && <div className="grid sm:grid-cols-3 gap-4"><div><label className="label">Currency</label><select className="field" value={answers.compensation?.currency || "INR"} onChange={e=>set("compensation",{...(answers.compensation||{}),currency:e.target.value})}>{currencies.map(([code,name])=><option key={code} value={code}>{name} ({code})</option>)}</select></div><div><label className="label">Minimum</label><input className="field" type="number" min="0" value={answers.compensation?.min_amount ?? ""} onChange={e=>set("compensation",{...(answers.compensation||{}),min_amount:e.target.value===""?null:Number(e.target.value)})}/></div><div><label className="label">Unit</label><select className="field" value={answers.compensation?.unit || "annual"} onChange={e=>set("compensation",{...(answers.compensation||{}),unit:e.target.value})}><option>annual</option><option>monthly</option><option>hourly</option><option>monthly_stipend</option><option>project</option></select></div></div>}
          {step === 6 && <Choice name="primary_domains" choices={domains} answers={answers} toggle={toggle} />}
          {step === 7 && <><div className="rounded border border-[var(--line)] bg-[#f7f8f2] p-4"><div className="font-bold text-sm">Import from resume</div><label className="flex items-start gap-2 text-xs leading-5 muted mt-2"><input type="checkbox" checked={resumeConsent} onChange={e=>setResumeConsent(e.target.checked)}/><span>I consent to resume upload, parsing, and storage for my profile.</span></label><input className="field mt-3" type="file" accept=".pdf,.docx" disabled={uploading} onChange={e=>{const file=e.target.files?.[0];if(file)uploadResume(file)}}/>{uploading&&<p className="text-xs mt-2">Reading your resume…</p>}{answers.resume_filename&&<p className="text-xs mt-2 text-green-800">Imported from {answers.resume_filename}. Review and edit the fields below.</p>}</div><div className="mt-5 flex gap-2"><input className="field" value={skillDraft} onChange={e=>setSkillDraft(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"){e.preventDefault();addSkill()}}} placeholder="Add a skill, e.g. Python"/><button className="btn" type="button" onClick={addSkill}>Add</button></div><div className="mt-4 space-y-2">{(answers.skills||[]).map((skill,index)=><div className="grid grid-cols-[1fr_150px_auto] gap-2 items-center" key={`${skill.name}-${index}`}><input className="field" value={skill.name} onChange={e=>{const next=[...(answers.skills||[])];next[index]={...skill,name:e.target.value};set("skills",next)}}/><select className="field" value={skill.proficiency||"Intermediate"} onChange={e=>{const next=[...(answers.skills||[])];next[index]={...skill,proficiency:e.target.value};set("skills",next)}}>{["Beginner","Intermediate","Advanced","Expert"].map(level=><option key={level}>{level}</option>)}</select><button className="btn danger" type="button" aria-label={`Remove ${skill.name}`} onClick={()=>set("skills",(answers.skills||[]).filter((_,i)=>i!==index))}>Remove</button></div>)}</div></>}
          {step === 8 && <><div className="flex items-center justify-between gap-3"><p className="text-sm muted">Resume details are suggestions. Confirm every field before continuing.</p><button className="btn" type="button" onClick={addEducation}>Add education</button></div><p className="text-xs muted mt-2">Suggestions include published NIRF 2024 rankings and JoSAA 2026 participants; enter an institution manually if it is not listed.</p><div className="mt-4 space-y-4">{(answers.education||[]).map((item,index)=><div className="border border-[var(--line)] bg-white p-4" key={index}><div className="grid sm:grid-cols-2 gap-4"><div><label className="label">Qualification</label><input className="field" value={item.highest_qualification||""} onChange={e=>updateEducation(index,"highest_qualification",e.target.value)}/></div><div><label className="label">Degree</label><input className="field" value={item.degree||""} onChange={e=>updateEducation(index,"degree",e.target.value)} placeholder="B.Tech"/></div><div><label className="label">Institution</label><InstitutionSearch value={item.institution||""} institutions={institutionOptions} onChange={value=>updateEducation(index,"institution",value)}/></div><div><label className="label">Graduation year</label><input className="field" type="number" min="1960" max="2040" value={item.graduation_year||""} onChange={e=>updateEducation(index,"graduation_year",e.target.value===""?null:Number(e.target.value))}/></div><div><label className="label">Specialization</label><input className="field" value={item.specialization||""} onChange={e=>updateEducation(index,"specialization",e.target.value)}/></div></div>{(answers.education||[]).length>1&&<button className="btn danger mt-3" type="button" onClick={()=>set("education",(answers.education||[]).filter((_,i)=>i!==index))}>Remove entry</button>}</div>)}</div></>}
          {step === 9 && <div className="grid sm:grid-cols-2 gap-4"><div><label className="label">GitHub URL</label><input className="field" value={answers.github_url || ""} onChange={e=>set("github_url",e.target.value)}/></div><div><label className="label">LinkedIn URL</label><input className="field" value={answers.linkedin_url || ""} onChange={e=>set("linkedin_url",e.target.value)}/></div><div><label className="label">Website URL</label><input className="field" value={answers.website_url || ""} onChange={e=>set("website_url",e.target.value)}/></div></div>}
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

function Choice({name,choices,answers,toggle,single=false}:{name:string;choices:string[];answers:OnboardingAnswers;toggle:(name:string,value:string)=>void;single?:boolean}) {
  const selected = answers[name];
  return <div className="grid sm:grid-cols-2 gap-3">{choices.map(choice => {
    const active = single ? selected === choice : Array.isArray(selected) && selected.includes(choice);
    return <button key={choice} type="button" onClick={()=>toggle(name,choice)} className={`rounded-xl border p-3 text-left text-sm font-bold ${active?"border-[var(--blue)] bg-[#edf2ff] text-[var(--blue)]":"border-[var(--line)] bg-white"}`}>{choice}</button>;
  })}</div>;
}

function SearchSelect({value,options,placeholder,onQuery,onSelect}:{value:string;options:string[];placeholder:string;onQuery:(value:string)=>void;onSelect:(value:string)=>void}) {
  const [open,setOpen]=useState(false);
  const matches=options.filter(option=>option.toLowerCase().includes(value.trim().toLowerCase())).slice(0,12);
  const listId=useId();
  return <div className="relative">
    <input className="field" role="combobox" aria-controls={listId} aria-expanded={open} aria-autocomplete="list" value={value} placeholder={placeholder} onFocus={()=>setOpen(true)} onChange={event=>{onQuery(event.target.value);setOpen(true)}} onKeyDown={event=>{if(event.key==="Escape")setOpen(false);if(event.key==="Enter"&&matches.length===1){event.preventDefault();onSelect(matches[0]);setOpen(false)}}}/>
    {open&&matches.length>0&&<div id={listId} role="listbox" className="absolute z-20 mt-1 max-h-56 w-full overflow-auto rounded border border-[var(--line)] bg-white shadow-lg">{matches.map(option=><button type="button" role="option" aria-selected={option===value} className="block w-full px-3 py-2 text-left text-sm hover:bg-[#edf2ff]" key={option} onMouseDown={event=>event.preventDefault()} onClick={()=>{onSelect(option);setOpen(false)}}>{option}</button>)}</div>}
  </div>;
}

function InstitutionSearch({value,institutions,onChange}:{value:string;institutions:Institution[];onChange:(value:string)=>void}) {
  const [open,setOpen]=useState(false);
  const matches=institutions.filter(institution=>institution.name.toLowerCase().includes(value.trim().toLowerCase())).slice(0,10);
  const listId=useId();
  return <div className="relative">
    <input className="field" role="combobox" aria-controls={listId} aria-expanded={open} aria-autocomplete="list" value={value} placeholder="Search Indian institutions or enter manually" onFocus={()=>setOpen(true)} onChange={event=>{onChange(event.target.value);setOpen(true)}} onKeyDown={event=>{if(event.key==="Escape")setOpen(false);if(event.key==="Enter"&&matches.length===1){event.preventDefault();onChange(matches[0].name);setOpen(false)}}}/>
    {open&&value&&matches.length>0&&<div id={listId} role="listbox" className="absolute z-20 mt-1 max-h-60 w-full overflow-auto rounded border border-[var(--line)] bg-white shadow-lg">{matches.map(institution=><button type="button" role="option" aria-selected={institution.name===value} className="block w-full px-3 py-2 text-left hover:bg-[#edf2ff]" key={institution.name} onMouseDown={event=>event.preventDefault()} onClick={()=>{onChange(institution.name);setOpen(false)}}><span className="block text-sm">{institution.name}</span><span className="text-xs muted">{[institution.city,institution.state].filter(Boolean).join(", ")}{institution.sources?.length?` · ${institution.sources.map(source=>`${source.name} ${source.year}`).join(", ")}`:""}</span></button>)}</div>}
    {value&&matches.length===0&&<p className="mt-1 text-xs muted">Not in the catalogue? Your entered institution will be saved as provided.</p>}
  </div>;
}
