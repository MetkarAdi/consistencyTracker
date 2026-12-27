"use client";
import { useCallback, useEffect, useState } from "react";

type Row = { id: number; name?: string; title?: string };
type Version = { id: number; parent_id: number | null; state: string; proposal: Record<string, unknown> };
const field = "rounded border border-slate-300 bg-white px-2 py-1 text-sm";
const btn = "rounded border border-slate-300 px-3 py-1.5 text-sm disabled:opacity-50";
function day(offset: number) {
  const d = new Date(); d.setDate(d.getDate() + offset);
  return [d.getFullYear(), String(d.getMonth()+1).padStart(2,"0"), String(d.getDate()).padStart(2,"0")].join("-");
}
async function api(path: string, body?: object) {
  const response = await fetch("/api/backend" + path, body ? {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
  } : { cache: "no-store" });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Validation failed.");
  return result;
}
export function PlanningWorkspace({ kind }: { kind: "academic" | "fitness" }) {
  const academic = kind === "academic";
  const [user, setUser] = useState("1");
  const [rows, setRows] = useState<Row[]>([]);
  const [versions, setVersions] = useState<Version[]>([]);
  const [selected, setSelected] = useState<Version | null>(null);
  const [json, setJson] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [start, setStart] = useState(day(0));
  const [minutes, setMinutes] = useState("30");
  const [days, setDays] = useState("7");
  const [allowed, setAllowed] = useState<number[]>([]);
  const [trainingDays, setTrainingDays] = useState<string[]>([day(0), day(2), day(4)]);
  const [goals, setGoals] = useState("");
  const [experience, setExperience] = useState("beginner");
  const [preferences, setPreferences] = useState("");
  const [reviewed, setReviewed] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [item, setItem] = useState("");
  const [eventDay, setEventDay] = useState(day(0));
  const [mode, setMode] = useState("learning");
  const [status, setStatus] = useState("in_progress");
  const [confidence, setConfidence] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const [eventMinutes, setEventMinutes] = useState("30");
  const [attended, setAttended] = useState(true);
  const [recovery, setRecovery] = useState("");
  const [sets, setSets] = useState('[{"exercise_id":1,"set_number":1,"reps":8,"load_kg":null,"rpe":6}]');
  const [history, setHistory] = useState<unknown[]>([]);
  const load = useCallback(async () => {
    const q = "?user_id=" + encodeURIComponent(user);
    const [records, plans, events] = await Promise.all([
      api("/records/" + (academic ? "topics" : "exercises") + q),
      api("/planning/versions" + q + "&kind=" + kind),
      api("/planning/events/" + kind + q)
    ]);
    setRows(records); setVersions(plans); setHistory(events);
  }, [user, academic, kind]);
  useEffect(() => { setSelected(null); setAllowed([]); setItem(""); void load().catch(e => setMessage(String(e))); }, [load]);
  function selectVersion(v: Version) {
    setSelected(v); setJson(JSON.stringify(v.proposal, null, 2)); setConfirmed(false);
  }
  async function action(fn: () => Promise<void>) {
    setBusy(true); setMessage("");
    try { await fn(); } catch (e) { setMessage(String(e)); } finally { setBusy(false); }
  }
  function generate() {
    void action(async () => {
      const body: Record<string, unknown> = { user_id: Number(user), kind, parent_id: selected?.id ?? null };
      if (academic) {
        const map: Record<string, number> = {};
        const base = new Date(start + "T12:00:00");
        for (let i = 0; i < Number(days); i++) {
          const d = new Date(base); d.setDate(d.getDate()+i);
          const key = [d.getFullYear(), String(d.getMonth()+1).padStart(2,"0"), String(d.getDate()).padStart(2,"0")].join("-");
          map[key] = Number(minutes);
        }
        body.study = { minutes_by_day: map };
      } else body.fitness = { days: trainingDays, allowed_exercise_ids: allowed,
        max_minutes: Number(minutes), experience, goals, preferences, restrictions_reviewed: reviewed };
      const v = await api("/planning/generate", body) as Version;
      await load(); selectVersion(v); setMessage("Draft generated. Review before approval.");
    });
  }
  function saveEdit() {
    void action(async () => {
      if (!selected) return;
      const v = await api("/planning/versions/" + selected.id + "/edit",
        { user_id: Number(user), proposal: JSON.parse(json) }) as Version;
      await load(); selectVersion(v); setMessage("New draft version saved.");
    });
  }
  function approve() {
    void action(async () => {
      if (!selected || !confirmed) return;
      const v = await api("/planning/versions/" + selected.id + "/approve",
        { user_id: Number(user), approved: true }) as Version;
      await load(); selectVersion(v); setMessage("Version activated.");
    });
  }
  function logEvent() {
    void action(async () => {
      const body = academic ? { user_id: Number(user), topic_id: Number(item), day: eventDay,
        mode, status, minutes: Number(eventMinutes), confidence: confidence ? Number(confidence) : null,
        difficulty: difficulty ? Number(difficulty) : null } :
        { user_id: Number(user), day: eventDay, attended, recovery: recovery ? Number(recovery) : null,
          sets: attended ? JSON.parse(sets) : [] };
      await api("/planning/events/" + kind, body); await load(); setMessage("Progress recorded.");
    });
  }
  return <section className="mt-8 space-y-5 rounded-xl border bg-white p-5">
    <h2 className="text-xl font-semibold">{academic ? "Study" : "Fitness"} planning</h2>
    <label className="text-sm">Workspace user ID <input className={field} type="number" min="1" value={user} onChange={e => setUser(e.target.value)}/></label>
    <div className="space-y-3 rounded border p-3">
      <h3 className="font-semibold">Generate a draft</h3>
      {academic ? <div className="flex flex-wrap gap-3">
        <label>Start <input className={field} type="date" value={start} onChange={e => setStart(e.target.value)}/></label>
        <label>Days <input className={field} type="number" min="1" max="31" value={days} onChange={e => setDays(e.target.value)}/></label>
      </div> : <div className="space-y-2">
        <label>Goals <input className={field} value={goals} onChange={e => setGoals(e.target.value)}/></label>
        <label>Experience <select className={field} value={experience} onChange={e => setExperience(e.target.value)}>
          {["beginner","intermediate","advanced"].map(x => <option key={x}>{x}</option>)}</select></label>
        <label>Preferences <input className={field} value={preferences} onChange={e => setPreferences(e.target.value)}/></label>
        <label className="block">Training dates (comma separated) <input className={field} value={trainingDays.join(",")}
          onChange={e => setTrainingDays(e.target.value.split(","))}/></label>
        <p className="text-sm">Select exercises you have reviewed for your equipment and restrictions.</p>
        {rows.map(r => <label key={r.id} className="mr-3 text-sm"><input type="checkbox" checked={allowed.includes(r.id)}
          onChange={e => setAllowed(e.target.checked ? [...allowed, r.id] : allowed.filter(id => id !== r.id))}/> {r.name}</label>)}
        <label className="block text-sm"><input type="checkbox" checked={reviewed} onChange={e => setReviewed(e.target.checked)}/> I reviewed restrictions and permitted exercises</label>
      </div>}
      <label className="block text-sm">{academic ? "Available minutes per day" : "Maximum minutes per workout"} <input className={field} type="number" value={minutes} onChange={e => setMinutes(e.target.value)}/></label>
      <button className={btn} disabled={busy || (academic ? Number(days) > 31 : !allowed.length || !goals)} onClick={generate}>
        {selected ? "Generate adaptation from selected version" : "Generate proposal"}</button>
    </div>
    <div className="space-y-2">
      <h3 className="font-semibold">Version history</h3>
      {versions.map(v => <button key={v.id} className={btn + " mr-2"} onClick={() => selectVersion(v)}>#{v.id} {v.state}</button>)}
      {selected && <div className="space-y-2">
        <p className="text-sm">Version #{selected.id} · {selected.state} · Parent {selected.parent_id ?? "none"}</p>
        <p className="text-sm">{String(selected.proposal.explanation ?? "")}</p>
        <label className="block text-sm">Editable proposal (JSON)
          <textarea className={field + " block min-h-60 w-full font-mono"} value={json} onChange={e => { setJson(e.target.value); setConfirmed(false); }}/></label>
        <button className={btn} disabled={busy} onClick={saveEdit}>Save as new draft</button>
        {selected.state === "draft" && <div>
          <label className="mr-3 text-sm"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/> Approve saved version</label>
          <button className={btn} disabled={busy || !confirmed || json !== JSON.stringify(selected.proposal, null, 2)} onClick={approve}>Activate</button>
        </div>}
      </div>}
    </div>
    <div className="space-y-2 rounded border p-3">
      <h3 className="font-semibold">Record actual progress</h3>
      <label>Date <input className={field} type="date" value={eventDay} onChange={e => setEventDay(e.target.value)}/></label>
      {academic ? <>
        <label className="block">Topic <select className={field} value={item} onChange={e => setItem(e.target.value)}>
          <option value="">Select topic</option>{rows.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}</select></label>
        <label>Mode <select className={field} value={mode} onChange={e => setMode(e.target.value)}>{["learning","confidence","practice","revision"].map(x => <option key={x}>{x}</option>)}</select></label>
        <label className="block">Status <select className={field} value={status} onChange={e => setStatus(e.target.value)}>{["not_started","in_progress","complete"].map(x => <option key={x}>{x}</option>)}</select></label>
        <label>Minutes <input className={field} type="number" value={eventMinutes} onChange={e => setEventMinutes(e.target.value)}/></label>
        <label className="block">Confidence (1–5) <input className={field} value={confidence} onChange={e => setConfidence(e.target.value)}/></label>
        <label>Difficulty (1–5) <input className={field} value={difficulty} onChange={e => setDifficulty(e.target.value)}/></label>
      </> : <>
        <label><input type="checkbox" checked={attended} onChange={e => setAttended(e.target.checked)}/> Attended</label>
        <label className="block">Recovery (1–5) <input className={field} value={recovery} onChange={e => setRecovery(e.target.value)}/></label>
        <p className="text-sm">Exercise IDs: {rows.map(r => r.id + " " + r.name).join(", ")}</p>
        <label className="block">Actual sets (JSON)<textarea className={field + " block w-full"} value={sets} onChange={e => setSets(e.target.value)}/></label>
      </>}
      <button className={btn} disabled={busy || (academic && !item)} onClick={logEvent}>Record</button>
      <details><summary className="text-sm">Recorded history ({history.length})</summary><pre className="overflow-auto text-xs">{JSON.stringify(history, null, 2)}</pre></details>
    </div>
    <p role="status" className="text-sm">{message}</p>
  </section>;
}
