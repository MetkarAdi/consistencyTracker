"use client";
import { useCallback, useEffect, useState } from "react";
import { useWorkspace, WorkspaceInput, localDate } from "@/lib/analytics-api";
import { Activity, Reminder, LocalEntity, list, queue, status, sync, resolveConflict, cachedTopics } from "@/lib/offline";
import { enableNotifications } from "@/components/pwa-status";

const field = "rounded-lg border border-stone-300 bg-white px-2 py-2 text-sm";
const btn = "rounded-xl border border-stone-300 px-3 py-2 text-sm disabled:opacity-50";
const panel = "space-y-3 rounded-2xl border border-stone-200 bg-white p-5";
const categories: Reminder["category"][] = ["study","gym","exams","office","weekly_reviews"];
const dayNames = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
export function SyncWorkspace() {
  const { user, changeUser } = useWorkspace();
  const [entities, setEntities] = useState<LocalEntity[]>([]);
  const [counts, setCounts] = useState({ pending: 0, conflicts: 0 });
  const [message, setMessage] = useState("");
  const [topics, setTopics] = useState<{ id: number; name: string }[]>([]);
  const [topic, setTopic] = useState("");
  const [online, setOnline] = useState(true);
  const [area, setArea] = useState<Activity["area"]>("university");
  const [day, setDay] = useState(localDate);
  const [minutes, setMinutes] = useState("30");
  const [mode, setMode] = useState<Activity["mode"]>("general");
  const [note, setNote] = useState("");
  const [category, setCategory] = useState<Reminder["category"]>("study");
  const [title, setTitle] = useState("Study reminder");
  const [at, setAt] = useState("09:00");
  const [weekdays, setWeekdays] = useState<number[]>([0,1,2,3,4]);
  const [date, setDate] = useState("");
  const [editing, setEditing] = useState<string | undefined>();
  const [enabled, setEnabled] = useState(true);
  const reload = useCallback(async () => {
    const id = Number(user); if (!id) return;
    const [rows, s] = await Promise.all([list(id), status(id)]); setEntities(rows); setCounts(s);
  }, [user]);
  useEffect(() => {
    void reload().catch(e => setMessage(String(e)));
    const update = () => { void reload().catch(() => {}); };
    window.addEventListener("consistency-updated", update);
    const timer = setInterval(update, 5000);
    return () => { clearInterval(timer); window.removeEventListener("consistency-updated", update); };
  }, [reload]);
  useEffect(() => {
    const id = Number(user); if (!id) return;
    let live = true;
    const loadTopics = async () => {
      let rows = await cachedTopics(id);
      if (navigator.onLine) {
        try {
          const r = await fetch("/api/backend/records/topics?user_id=" + id, { cache: "no-store" });
          if (r.ok) rows = await cachedTopics(id, (await r.json()).map((t: { id: number; name: string }) => ({ id: t.id, name: t.name })));
        } catch { /* Use the last locally cached topic list. */ }
      }
      if (live) setTopics(rows);
    };
    const update = () => setOnline(navigator.onLine);
    update(); window.addEventListener("online",update); window.addEventListener("offline",update);
    void loadTopics().catch(() => {});
    setTopic("");
    return () => { live = false; window.removeEventListener("online",update); window.removeEventListener("offline",update); };
  }, [user]);
  async function action(fn: () => Promise<void>) {
    try { await fn(); await reload(); window.dispatchEvent(new Event("consistency-sync")); }
    catch (e) { setMessage(String(e)); }
  }
  function saveActivity() {
    void action(async () => {
      if (!day || !Number.isInteger(Number(minutes)) || Number(minutes) < 1 || Number(minutes) > 1440) throw Error("Check date and minutes.");
      await queue(Number(user),"activity",{area,day,minutes:Number(minutes),mode,note,topic_id:area === "university" && topic ? Number(topic) : null});
      setNote(""); setMessage("Activity saved to the outbox.");
    });
  }
  function saveReminder() {
    void action(async () => {
      if (!title.trim() || !at || (!date && !weekdays.length)) throw Error("Provide a title, time and days.");
      await queue(Number(user),"reminder",{category,title,at,weekdays:weekdays.length ? weekdays : [0],
        date:date || null,enabled},editing);
      setEditing(undefined); setMessage("Reminder saved.");
    });
  }
  function editReminder(e: LocalEntity) {
    const r = e.payload as Reminder;
    setEditing(e.entity_id); setCategory(r.category); setTitle(r.title); setAt(r.at.slice(0,5));
    setWeekdays(r.weekdays); setDate(r.date || ""); setEnabled(r.enabled);
  }
  return <div className="space-y-5">
    <header className="space-y-3"><p className="text-sm text-accent">Personal workspace</p>
      <h1 className="text-4xl font-semibold tracking-tight">Activity & reminders</h1>
      <WorkspaceInput user={user} changeUser={changeUser}/></header>
    <section className={panel}><h2 className="text-lg font-semibold">Cloud synchronization</h2>
      <p>{counts.pending} queued · {counts.conflicts} conflicts · {online ? "Online" : "Offline"}</p>
      <button className={btn} onClick={() => void action(async () => { await sync(Number(user),true); setMessage("Sync attempted."); })}>Sync now</button>
      {entities.filter(e => e.conflict).map(e => <div key={e.entity_id} className="rounded-lg border border-amber-300 p-3">
        <p className="text-sm">Conflict in {e.kind} · local revision {e.revision}</p>
        <p className="text-xs">Local</p><pre className="overflow-auto text-xs">{JSON.stringify(e.payload,null,2)}</pre>
        <p className="text-xs">Cloud</p><pre className="overflow-auto text-xs">{JSON.stringify(e.conflict,null,2)}</pre>
        <button className={btn} onClick={() => void action(async () => { await resolveConflict(Number(user),e.entity_id,true); setMessage("Local version queued."); })}>Keep local</button>{" "}
        <button className={btn} onClick={() => void action(async () => { await resolveConflict(Number(user),e.entity_id,false); setMessage("Cloud version retained."); })}>Use cloud</button>
      </div>)}
    </section>
    <section className={panel}><h2 className="text-lg font-semibold">Log activity</h2>
      <div className="flex flex-wrap gap-3">
        <label>Area <select className={field} value={area} onChange={e => setArea(e.target.value as Activity["area"])}>
          {["office","university","fitness","personal"].map(x => <option key={x}>{x}</option>)}</select></label>
        <label>Date <input className={field} type="date" value={day} onChange={e => setDay(e.target.value)}/></label>
        <label>Minutes <input className={field + " w-24"} type="number" min="1" max="1440" value={minutes} onChange={e => setMinutes(e.target.value)}/></label>
        <label>Type <select className={field} value={mode} onChange={e => setMode(e.target.value as Activity["mode"])}>
          {["general","learning","practice","revision"].map(x => <option key={x}>{x}</option>)}</select></label>
      </div>
      {area === "university" && <label className="block">Topic <select className={field} value={topic} onChange={e => setTopic(e.target.value)}>
        <option value="">General study</option>{topics.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label>}
      <label className="block">Note <textarea className={field + " block w-full"} maxLength={1000} value={note} onChange={e => setNote(e.target.value)}/></label>
      <button className={btn} onClick={saveActivity}>Save activity</button>
    </section>
    <section className={panel}><h2 className="text-lg font-semibold">Reminders</h2>
      <p className="text-sm text-muted">Reminders are checked while the app is open. They may be delayed when the browser is suspended.</p>
      <button className={btn} onClick={() => void enableNotifications().then(() => setMessage("Notifications enabled.")).catch(e => setMessage(String(e)))}>Enable notifications</button>
      <div className="flex flex-wrap gap-3">
        <label>Category <select className={field} value={category} onChange={e => setCategory(e.target.value as Reminder["category"])}>
          {categories.map(x => <option key={x}>{x}</option>)}</select></label>
        <label>Time <input className={field} type="time" value={at} onChange={e => setAt(e.target.value)}/></label>
        <label>One-time date <input className={field} type="date" value={date} onChange={e => setDate(e.target.value)}/></label>
      </div>
      <label className="block">Title <input className={field + " block w-full"} value={title} maxLength={160} onChange={e => setTitle(e.target.value)}/></label>
      {!date && <div className="flex flex-wrap gap-3">{dayNames.map((d,i) => <label key={d} className="text-sm"><input type="checkbox" checked={weekdays.includes(i)}
        onChange={e => setWeekdays(e.target.checked ? [...weekdays,i] : weekdays.filter(n => n !== i))}/> {d}</label>)}</div>}
      <label><input type="checkbox" checked={enabled} onChange={e => setEnabled(e.target.checked)}/> Enabled</label>
      <div><button className={btn} onClick={saveReminder}>{editing ? "Save reminder" : "Add reminder"}</button>{" "}
        {editing && <button className={btn} onClick={() => { setEditing(undefined); setEnabled(true); }}>Cancel edit</button>}</div>
      {entities.filter(e => e.kind === "reminder").map(e => {
        const r = e.payload as Reminder;
        return <div key={e.entity_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3">
          <span>{r.title} · {r.at.slice(0,5)} · {r.enabled ? "Enabled" : "Paused"} {e.pending && "· Queued"}</span>
          <button className={btn} onClick={() => editReminder(e)}>Edit</button></div>;
      })}
    </section>
    <section className={panel}><h2 className="text-lg font-semibold">Recent activity</h2>
      {entities.filter(e => e.kind === "activity").sort((a,b) => (b.payload as Activity).day.localeCompare((a.payload as Activity).day)).slice(0,20).map(e => {
        const a = e.payload as Activity;
        return <p key={e.entity_id} className="text-sm">{a.day} · {a.area} · {a.minutes} min {e.pending && "· Queued"}</p>;
      })}
    </section>
    <p role="status" className="text-sm">{message}</p>
  </div>;
}
