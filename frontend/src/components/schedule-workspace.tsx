"use client";
import { WORKSPACE_USER_ID } from "@/lib/analytics-api";
import { useCallback, useEffect, useState } from "react";
import { CalendarDays } from "lucide-react";

type Block = { id: string; title: string; area: string; start: string; end: string; explanation: string; priority_explanation?: string | null; recovery_minutes?: number };
type Version = { id: number; parent_id: number | null; state: string;
  request: { horizon: { start: string; end: string }; movable_fixed_ids?: string[];
    items: { id: string; minutes: number; required: boolean; fixed_start?: string | null }[] };
  result: { blocks: Block[]; unplanned: string[]; explanation: string; advice?: { explanation: string } } };
type Placement = { id: string; start: string };
type InputItem = { id: string; title: string; area: string; minutes: number; priority?: number;
  required?: boolean; fixed_start?: string | null; deadline?: string | null; recovery_minutes?: number;
  preferred?: InputWindow[]; windows?: InputWindow[] };
type InputWindow = { start: string; end: string };
type InputData = { items: InputItem[]; availability: InputWindow[]; horizon: InputWindow; movable_fixed_ids: string[];
  daily_flexible_minutes: number; ai_advice: boolean };
const field = "ui-field";
const btn = "ui-button";
function local(d: Date) {
  return [d.getFullYear(), String(d.getMonth()+1).padStart(2,"0"), String(d.getDate()).padStart(2,"0")].join("-")
    + "T" + String(d.getHours()).padStart(2,"0") + ":" + String(Math.floor(d.getMinutes()/5)*5).padStart(2,"0");
}
function initial() {
  const a = new Date(); a.setHours(0,0,0,0);
  const b = new Date(a); b.setDate(b.getDate()+7);
  const c = new Date(a); c.setHours(9);
  const d = new Date(a); d.setHours(17);
  return { user_id: 1, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    horizon: { start: local(a), end: local(b) }, availability: [{ start: local(c), end: local(d) }],
    items: [{ id: "example", title: "Example study block", area: "university", minutes: 30,
      priority: 3, required: true }], movable_fixed_ids: [], daily_flexible_minutes: 360, ai_advice: false };
}
async function api(path: string, body?: object) {
  const r = await fetch("/api/backend/schedules" + path, body ? {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
  } : { cache: "no-store" });
  const result = await r.json();
  if (!r.ok) throw new Error(typeof result.detail === "string" ? result.detail : JSON.stringify(result.detail));
  return result;
}
export function ScheduleWorkspace() {
  const user = WORKSPACE_USER_ID;
  const [input, setInput] = useState("");
  useEffect(() => { setInput(JSON.stringify(initial(), null, 2)); }, []);
  const [versions, setVersions] = useState<Version[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [selected, setSelected] = useState<Version | null>(null);
  const [placements, setPlacements] = useState<Placement[]>([]);
  const [view, setView] = useState<"calendar" | "agenda">("calendar");
  const [confirm, setConfirm] = useState(false);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [actualId, setActualId] = useState("");
  const [actualMinutes, setActualMinutes] = useState("30");
  const [complete, setComplete] = useState(false);
  const [from, setFrom] = useState(() => local(new Date()));
  const load = useCallback(async () => {
    const q = "?user_id=" + encodeURIComponent(user);
    const [list, active] = await Promise.all([api("/versions" + q), api("/active" + q)]);
    setVersions(list); setActiveId(active?.id ?? null);
  }, [user]);
  useEffect(() => { setSelected(null); void load().catch(e => setMessage(String(e))); }, [load]);
  function choose(v: Version) {
    setSelected(v); setPlacements(v.result.blocks.map(b => ({ id: b.id, start: b.start.slice(0,16) })));
    setConfirm(false); setAck(false); setActualId("");
  }
  async function action(fn: () => Promise<void>) {
    setBusy(true); setMessage("");
    try { await fn(); } catch (e) { setMessage(String(e)); } finally { setBusy(false); }
  }
  function changed() {
    return !!selected && JSON.stringify(placements) !== JSON.stringify(selected.result.blocks.map(b => ({ id: b.id, start: b.start.slice(0,16) })));
  }
  async function refresh(v: Version) { await load(); choose(v); }
  function parsed(): InputData | null {
    try { const d = JSON.parse(input); return Array.isArray(d.items) && Array.isArray(d.availability) ? d : null; }
    catch { return null; }
  }
  function update(fn: (d: InputData) => void) {
    const d = parsed(); if (!d) return;
    fn(d); setInput(JSON.stringify(d, null, 2));
  }
  function move(id: string, start: string) {
    setPlacements(old => old.map(p => p.id === id ? { ...p, start } : p)); setConfirm(false);
  }
  function seed() {
    void action(async () => {
      const data = JSON.parse(input);
      const r = await api("/suggest-input", { user_id: Number(user), timezone: data.timezone, horizon: data.horizon });
      setInput(JSON.stringify(r.input, null, 2)); setMessage(["Imported suggestions. Review all fields.", ...r.warnings].join(" "));
    });
  }
  function generate() {
    void action(async () => {
      const data = JSON.parse(input); data.user_id = Number(user);
      const v = await api("/generate", data) as Version;
      await refresh(v); setMessage("Draft generated.");
    });
  }
  function edit() {
    if (!selected) return;
    void action(async () => {
      const v = await api("/versions/" + selected.id + "/edit", { user_id: Number(user), placements }) as Version;
      await refresh(v); setMessage("Edited schedule saved as a new draft.");
    });
  }
  function decide(decision: "approve" | "reject") {
    if (!selected || !confirm) return;
    void action(async () => {
      const v = await api("/versions/" + selected.id + "/" + decision,
        { user_id: Number(user), confirmed: true, acknowledge_unplanned: ack }) as Version;
      await refresh(v); setMessage(decision === "approve" ? "Schedule activated." : "Draft rejected.");
    });
  }
  const blocks = selected?.result.blocks ?? [];
  const data = parsed();
  const dates: string[] = [];
  if (selected) {
    const cursor = new Date(selected.request.horizon.start.slice(0,10) + "T00:00:00Z");
    const end = selected.request.horizon.end;
    while (cursor.toISOString().slice(0,10) < end.slice(0,10) ||
      (cursor.toISOString().slice(0,10) === end.slice(0,10) && end.slice(11,16) !== "00:00")) {
      dates.push(cursor.toISOString().slice(0,10)); cursor.setUTCDate(cursor.getUTCDate()+1);
      if (dates.length > 15) break;
    }
  }
  return <section id="schedule-planner" className="ui-panel mt-6 space-y-5 form-stack">
    <h2 className="section-title"><CalendarDays size={19}/> Schedule planner</h2>
    <details className="workspace-details space-y-3">
      <summary className="font-semibold">Scheduling inputs</summary>
      <p className="text-sm">Edit availability, fixed commitments, tasks, deadlines, preferred windows and recovery minutes.
        Times use local five-minute increments. Fixed moves require IDs in movable_fixed_ids.</p>
      {data && <div className="space-y-3">
        <h3 className="font-medium">Horizon</h3>
        <div className="flex flex-wrap gap-2">{(["start","end"] as const).map(k => <input key={k}
          aria-label={"Horizon " + k} className={field} type="datetime-local" step="300"
          value={data.horizon[k].slice(0,16)} onChange={e => update(d => { d.horizon[k] = e.target.value; })}/>)}</div>
        <h3 className="font-medium">Availability</h3>
        {data.availability.map((w, i) => <div key={i} className="flex flex-wrap gap-2">
          {(["start","end"] as const).map(k => <input key={k} aria-label={"Availability " + k}
            className={field} type="datetime-local" step="300" value={w[k].slice(0,16)}
            onChange={e => update(d => { d.availability[i][k] = e.target.value; })}/>)}
          <button className={btn} onClick={() => update(d => { d.availability.splice(i,1); })}>Remove</button>
        </div>)}
        <button className={btn} onClick={() => update(d => { d.availability.push({ start: "", end: "" }); })}>Add window</button>
        <h3 className="font-medium">Tasks and commitments</h3>
        {data.items.map((t, i) => <div key={i} className="flex flex-wrap items-center gap-2 rounded border p-2">
          <input className={field} aria-label="Title" value={t.title} onChange={e => update(d => { d.items[i].title = e.target.value; })}/>
          <select className={field} value={t.area} onChange={e => update(d => { d.items[i].area = e.target.value; })}>
            {["office","university","fitness","personal","rest"].map(a => <option key={a}>{a}</option>)}</select>
          <label className="text-sm">Minutes <input className={field + " w-16"} type="number" step="5" value={t.minutes}
            onChange={e => update(d => { d.items[i].minutes = Number(e.target.value); })}/></label>
          <label className="text-sm">Priority <input className={field + " w-14"} type="number" min="1" max="5" value={t.priority ?? 3}
            onChange={e => update(d => { d.items[i].priority = Number(e.target.value); })}/></label>
          <label className="text-sm">Fixed start <input className={field} type="datetime-local" step="300" value={t.fixed_start ?? ""}
            onChange={e => update(d => { d.items[i].fixed_start = e.target.value || null;
              if (!e.target.value) d.movable_fixed_ids = d.movable_fixed_ids.filter(id => id !== t.id); })}/></label>
          <label className="text-sm">Deadline <input className={field} type="datetime-local" step="300" value={t.deadline ?? ""}
            onChange={e => update(d => { d.items[i].deadline = e.target.value || null; })}/></label>
          <label className="text-sm">Recovery minutes <input className={field + " w-16"} type="number" step="5" value={t.recovery_minutes ?? 0}
            onChange={e => update(d => { d.items[i].recovery_minutes = Number(e.target.value); })}/></label>
          <label className="text-sm"><input type="checkbox" checked={t.required ?? true}
            onChange={e => update(d => { d.items[i].required = e.target.checked; })}/> Required</label>
          {t.fixed_start && <label className="text-sm"><input type="checkbox" checked={data.movable_fixed_ids.includes(t.id)}
            onChange={e => update(d => { d.movable_fixed_ids = e.target.checked ? [...d.movable_fixed_ids,t.id] : d.movable_fixed_ids.filter(id => id !== t.id); })}/> Permit moving</label>}
          <details className="w-full"><summary className="text-sm">Time windows</summary>
            {(["windows","preferred"] as const).map(kind => <div key={kind} className="space-y-1">
              <span className="text-sm">{kind === "windows" ? "Permitted windows" : "Preferred windows"}</span>
              {(t[kind] ?? []).map((w, j) => <div key={j} className="flex flex-wrap gap-2">
                {(["start","end"] as const).map(k => <input key={k} className={field} type="datetime-local" step="300"
                  value={w[k].slice(0,16)} onChange={e => update(d => { d.items[i][kind]![j][k] = e.target.value; })}/>)}
                <button className={btn} onClick={() => update(d => { d.items[i][kind]!.splice(j,1); })}>Remove</button>
              </div>)}
              <button className={btn} onClick={() => update(d => {
                (d.items[i][kind] ??= []).push({ ...d.horizon });
              })}>Add window</button>
            </div>)}
          </details>
          <button className={btn} onClick={() => update(d => { d.items.splice(i,1); d.movable_fixed_ids = d.movable_fixed_ids.filter(id => id !== t.id); })}>Remove</button>
        </div>)}
        <button className={btn} onClick={() => update(d => { d.items.push({ id: "task-" + Date.now(), title: "New task",
          area: "personal", minutes: 30, priority: 3, required: true }); })}>Add task</button>
        <label className="block text-sm">Daily flexible limit <input className={field} type="number" step="5" value={data.daily_flexible_minutes}
          onChange={e => update(d => { d.daily_flexible_minutes = Number(e.target.value); })}/></label>
        <label className="text-sm"><input type="checkbox" checked={data.ai_advice}
          onChange={e => update(d => { d.ai_advice = e.target.checked; })}/> Request AI prioritization</label>
      </div>}
      <details><summary className="text-sm">Advanced inputs, preferred windows and horizon</summary>
      <textarea className={field + " block min-h-64 w-full font-mono"} value={input} onChange={e => setInput(e.target.value)}/></details>
      <button className={btn} disabled={busy} onClick={seed}>Import existing records</button>{" "}
      <button className={btn + " primary-action"} disabled={busy} onClick={generate}>Generate draft</button>
    </details>
    <div className="space-y-3">
      <h3 className="font-semibold">Schedule versions</h3>
      {versions.map(v => <button key={v.id} className={btn + " mr-2"} onClick={() => choose(v)}>#{v.id} {v.id === activeId ? "active" : v.state}</button>)}
      {selected && <>
        <p className="text-sm">Version #{selected.id} · {selected.state} · Parent {selected.parent_id ?? "none"}</p>
        <p className="text-sm">{selected.result.explanation} {selected.result.advice?.explanation}</p>
        {!!selected.result.unplanned.length && <p className="text-sm text-warning">Unplanned: {selected.result.unplanned.join(", ")}</p>}
        <div className="flex gap-2"><button className={btn} aria-pressed={view === "calendar"} onClick={() => setView("calendar")}>Calendar</button>
          <button className={btn} aria-pressed={view === "agenda"} onClick={() => setView("agenda")}>Agenda</button></div>
        {view === "calendar" && <div className="calendar-week">
          {dates.map(d => <div key={d} className="calendar-day">
            <h4 className="text-sm font-semibold">{new Date(d + "T12:00:00Z").toLocaleDateString(undefined, { weekday: "short", day: "numeric", timeZone: "UTC" })}</h4>
            {placements.filter(p => p.start.startsWith(d)).sort((a,b) => a.start.localeCompare(b.start)).map(p => {
              const b = blocks.find(x => x.id === p.id);
              const fixed = !!selected.request.items.find(t => t.id === p.id)?.fixed_start;
              const locked = fixed && !selected.request.movable_fixed_ids?.includes(p.id);
              return <div key={p.id} className={"calendar-block area-" + (b?.area ?? "personal")}>
                <input aria-label={"Start time for " + (b?.title ?? p.id)} className="w-full" disabled={locked} type="time" step="300" value={p.start.slice(11,16)}
                  onChange={e => move(p.id, d + "T" + e.target.value)}/>
                <div className="mt-2 font-medium">{b?.title}</div><small className="text-muted">{fixed ? "Fixed" : "Flexible"} · {b?.area}</small></div>;
            })}
          </div>)}
        </div>}
        <div className="space-y-2">
          <h4 className="font-semibold">{view === "agenda" ? "Agenda" : "Edit placements"}</h4>
          {placements.map((p, i) => {
            const b = blocks.find(x => x.id === p.id);
            const fixed = !!selected.request.items.find(t => t.id === p.id)?.fixed_start;
            const locked = fixed && !selected.request.movable_fixed_ids?.includes(p.id);
            return <div key={p.id} className="flex flex-wrap items-center gap-2 rounded border p-2 text-sm">
              <span>{b?.title ?? p.id} · {fixed ? "Fixed" : "Flexible"} · {b?.area}</span>
              <input aria-label={"Start date and time for " + (b?.title ?? p.id)} className={field} disabled={locked} type="datetime-local" step="300" value={p.start}
                onChange={e => { const next = [...placements]; next[i] = { ...p, start: e.target.value }; setPlacements(next); setConfirm(false); }}/>
              <span className="text-muted">{b?.explanation} {b?.priority_explanation}
                {!!b?.recovery_minutes && " · " + b.recovery_minutes + " min recovery"}</span>
              {!selected.request.items.find(t => t.id === p.id)?.required && <button className={btn} onClick={() => {
                setPlacements(placements.filter(x => x.id !== p.id)); setConfirm(false);
              }}>Omit</button>}
            </div>;
          })}
          {selected.result.unplanned.filter(id => !placements.some(p => p.id === id)).map(id =>
            <button key={id} className={btn} onClick={() => { setPlacements([...placements,
              { id, start: selected.request.horizon.start.slice(0,16) }]); setConfirm(false); }}>Add {id}</button>)}
          <button className={btn} disabled={busy || !changed()} onClick={edit}>Validate and save new draft</button>
        </div>
        {selected.state === "draft" && <div className="space-y-2">
          <label className="block text-sm"><input type="checkbox" checked={confirm} onChange={e => setConfirm(e.target.checked)}/> Confirm decision on saved version</label>
          {!!selected.result.unplanned.length && <label className="block text-sm"><input type="checkbox" checked={ack} onChange={e => setAck(e.target.checked)}/> Acknowledge unplanned tasks</label>}
          <button className={btn + " primary-action"} disabled={busy || !confirm || changed() || (!!selected.result.unplanned.length && !ack)} onClick={() => decide("approve")}>Approve</button>{" "}
          <button className={btn} disabled={busy || !confirm || changed()} onClick={() => decide("reject")}>Reject</button>
        </div>}
        {selected.state === "approved" && <div className="space-y-2 rounded border p-3">
          <h4 className="font-semibold">Actual activity and replanning</h4>
          <select className={field} value={actualId} onChange={e => setActualId(e.target.value)}>
            <option value="">Select task</option>{blocks.map(b => <option key={b.id} value={b.id}>{b.title}</option>)}</select>
          <label className="text-sm">Total actual minutes <input className={field} type="number" step="5" value={actualMinutes} onChange={e => setActualMinutes(e.target.value)}/></label>
          <label className="text-sm"><input type="checkbox" checked={complete} onChange={e => setComplete(e.target.checked)}/> Complete</label>
          <button className={btn} disabled={busy || !actualId} onClick={() => void action(async () => {
            await api("/actuals", { user_id: Number(user), version_id: selected.id, item_id: actualId,
              actual_minutes: Number(actualMinutes), complete }); setMessage("Activity recorded.");
          })}>Record</button>
          <label className="block text-sm">Replan from <input className={field} type="datetime-local" step="300" value={from} onChange={e => setFrom(e.target.value)}/></label>
          <button className={btn} disabled={busy} onClick={() => void action(async () => {
            const v = await api("/versions/" + selected.id + "/replan", { user_id: Number(user), from_time: from }) as Version;
            await refresh(v); setMessage("Replanned as a draft.");
          })}>Replan</button>
        </div>}
      </>}
    </div>
    <p role="status" className="text-sm">{message}</p>
  </section>;
}
