"use client";

import { useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { api } from "@/lib/api";

export default function NotificationsPage(){
  const [notifications,setNotifications]=useState<any[]>([]);
  const [error,setError]=useState("");
  async function load(){try{const d=await api<any>("/api/v1/notifications");setNotifications(d.notifications||[])}catch(e){setError(e instanceof Error?e.message:"Could not load notifications")}}
  useEffect(()=>{load()},[]);
  async function read(id:string){await api(`/api/v1/notifications/${id}/read`,{method:"PATCH"});load()}
  async function readAll(){await api("/api/v1/notifications/read-all",{method:"POST"});load()}
  return <AppShell>
    <div className="flex justify-between items-end mb-6"><div><h1 className="text-2xl font-black">Notifications</h1><p className="muted text-sm mt-1">Matches, deadlines, discoveries, and follow-ups.</p></div><button className="btn" onClick={readAll}>Mark all read</button></div>
    {error&&<div className="toast-error mb-4">{error}</div>}
    {notifications.length===0?<div className="card p-8 text-center muted">No notifications yet.</div>:<div className="space-y-3">{notifications.map(n=><article key={n.id} className={`card p-4 ${n.is_read?"":"border-l-4 border-l-[var(--blue)]"}`}><div className="flex justify-between gap-4"><div><span className="pill">{n.category}</span><h2 className="font-black mt-2">{n.title}</h2><p className="text-sm muted mt-1">{n.message}</p></div>{!n.is_read&&<button className="btn h-fit" onClick={()=>read(n.id)}>Mark read</button>}</div></article>)}</div>}
  </AppShell>
}
