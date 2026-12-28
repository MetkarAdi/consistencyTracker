"use client";
import { useCallback, useEffect, useState } from "react";
import { Bell, Clock, Plus, Pause, Play, Settings2, Check, X, Activity, History, ShieldCheck } from "lucide-react";
import { WORKSPACE_USER_ID } from "@/lib/analytics-api";

type Kind = "morning" | "evening" | "weekly" | "monitor";
type Permission = "observe" | "recommend" | "execute";
type Config = { timezone: string; hour: number; minute: number; weekday: number; interval_minutes: number;
  checks: string[]; deadline_days: number; neglect_days: number; stall_days: number; workload_minutes: number };
type Job = { id: number; name: string; kind: Kind; permission: Permission; enabled: boolean; config: Config;
  revision: number; next_run_at: string | null; failures: number; last_error: string | null };
type Notice = { id: number; automation_id: number; title: string; explanation: string; evidence: object;
  recommendation: string | null; proposal: { title: string; duration_minutes: number } | null;
  state: string; created_at: string; task_id: number | null };
type Run = { id: number; scheduled_at: string; finished_at: string; notification_count: number };
const user_id = Number(WORKSPACE_USER_ID);
const kinds: Kind[] = ["morning", "evening", "weekly", "monitor"];
const checks = ["deadlines", "conflicts", "subjects", "workouts", "goals", "workload"];
const names: Record<Kind, string> = { morning: "Morning briefing", evening: "Evening check-in",
  weekly: "Weekly progress review", monitor: "Proactive monitoring" };
const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const initial = (kind: Kind): Config => ({ timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
  hour: kind === "evening" ? 20 : 8, minute: 0, weekday: 6, interval_minutes: 60, checks: [...checks],
  deadline_days: 3, neglect_days: 7, stall_days: 14, workload_minutes: 360 });
async function api(path: string, method = "GET", body?: object) {
  const r = await fetch("/api/backend/automations" + path, { method, cache: "no-store",
    headers: body ? { "Content-Type": "application/json" } : undefined, body: body ? JSON.stringify(body) : undefined });
  const data = await r.json();
  if (!r.ok) throw Error(typeof data.detail === "string" ? data.detail : "Check the supplied settings.");
  return data;
}
const stamp = (s: string | null) => s ? new Date(s.endsWith("Z") || /[+-]\d\d:\d\d$/.test(s) ? s : s + "Z").toLocaleString() : "Paused";
function pretty(s: string) { return s[0].toUpperCase() + s.slice(1); }

export function AutomationWorkspace() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [notices, setNotices] = useState<Notice[]>([]);
  const [tab, setTab] = useState<"inbox" | "jobs">("inbox");
  const [edit, setEdit] = useState<Job | null>(null);
  const [history, setHistory] = useState<{ id: number; runs: Run[] } | null>(null);
  const [review, setReview] = useState<{ id: number; title: string; minutes: number } | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    const [j, n] = await Promise.all([api("?user_id=" + user_id), api("/notices?user_id=" + user_id)]);
    setJobs(j); setNotices(n);
  }, []);
  useEffect(() => { void load().catch(e => setError(String(e)));
    const timer = setInterval(() => void load().catch(() => {}), 60000); return () => clearInterval(timer); }, [load]);
  async function run(fn: () => Promise<void>) {
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(String(e)); } finally { setBusy(false); }
  }
  const fresh = (kind: Kind): Job => ({ id: 0, name: names[kind], kind, permission: "observe", enabled: false,
    config: initial(kind), revision: 0, next_run_at: null, failures: 0, last_error: null });
  const update = (v: Partial<Job>) => setEdit(e => e && ({ ...e, ...v }));
  const config = (v: Partial<Config>) => setEdit(e => e && ({ ...e, config: { ...e.config, ...v } }));
  async function save(j: Job) {
    await run(async () => {
      const body = { user_id, name: j.name, permission: j.permission, enabled: j.enabled, config: j.config };
      await api(j.id ? "/" + j.id : "", j.id ? "PUT" : "POST",
        j.id ? { ...body, revision: j.revision } : { ...body, kind: j.kind });
      setEdit(null); await load();
    });
  }
  async function noticeAction(id: number, action: string) {
    await run(async () => {
      await api("/notices/" + id + "/" + action, "POST", { user_id, confirmed: confirm,
        ...(action === "approve" && review ? { title: review.title, duration_minutes: review.minutes } : {}) });
      setReview(null); setConfirm(false); await load(); window.dispatchEvent(new Event("automation-notices-changed"));
    });
  }
  const timeInput = (label: string, key: "interval_minutes" | "deadline_days" | "neglect_days" | "stall_days" | "workload_minutes",
    min: number, max: number) => <label>{label}<input type="number" min={min} max={max} value={edit?.config[key] ?? min}
      onChange={e => config({ [key]: Number(e.target.value) })}/></label>;
  return <div className="context-workspace">
    <header className="page-heading workspace-heading"><div className="workspace-heading-main">
      <span className="workspace-symbol"><Activity size={25}/></span><div><p className="eyebrow">System</p>
        <h1 className="display-title">Automations</h1><p className="mt-2 text-muted">Scheduled briefings and proactive monitoring.</p>
      </div></div></header>
    <nav className="section-tabs" aria-label="Automation sections">
      <button className="ui-button" aria-pressed={tab === "inbox"} onClick={() => setTab("inbox")}><Bell size={16}/> Inbox ({notices.filter(n => n.state === "unread").length})</button>
      <button className="ui-button" aria-pressed={tab === "jobs"} onClick={() => setTab("jobs")}><Settings2 size={16}/> Automations</button>
    </nav>
    {error && <p role="alert" className="chat-error mt-4">{error}</p>}
    {tab === "inbox" && <section className="ui-panel mt-5 space-y-4"><h2 className="section-title"><Bell size={19}/> Notifications</h2>
      {!notices.length && <p className="text-muted">No notifications yet. Enable an automation to begin.</p>}
      {notices.map(n => <article key={n.id} className="record-row">
        <div className="intent-summary"><span>{n.state}</span><span>{stamp(n.created_at)}</span></div>
        <h3 className="mt-2 text-lg font-semibold">{n.title}</h3><p>{n.explanation}</p>
        {n.recommendation && <p className="mt-2 text-muted">{n.recommendation}</p>}
        <details className="proposal-details mt-2"><summary>Evidence</summary><pre className="overflow-auto text-xs">{JSON.stringify(n.evidence, null, 2)}</pre></details>
        <div className="mt-3 flex flex-wrap gap-2">
          {n.state === "unread" && <button className="ui-button" disabled={busy} onClick={() => void noticeAction(n.id, "read")}>Mark read</button>}
          {n.proposal && jobs.some(j => j.id === n.automation_id && j.enabled && j.permission === "execute") &&
            !["approved", "dismissed"].includes(n.state) && <button className="ui-button" onClick={() => {
            setReview({ id: n.id, title: n.proposal!.title, minutes: n.proposal!.duration_minutes }); setConfirm(false);
          }}>Review task proposal</button>}
          {!["approved", "dismissed"].includes(n.state) && <button className="ui-button" disabled={busy} onClick={() => void noticeAction(n.id, "dismiss")}>Dismiss</button>}
          {n.task_id && <span className="text-sm text-muted">Created task #{n.task_id}</span>}
        </div>
        {review?.id === n.id && <div className="inset-panel mt-3 space-y-3 form-stack">
          <label>Task title<input value={review.title} onChange={e => { setReview({ ...review, title: e.target.value }); setConfirm(false); }}/></label>
          <label>Minutes<input type="number" min={5} max={1440} value={review.minutes} onChange={e => {
            setReview({ ...review, minutes: Number(e.target.value) }); setConfirm(false); }}/></label>
          <label><input type="checkbox" checked={confirm} onChange={e => setConfirm(e.target.checked)}/> I approve creating this task</label>
          <button className="ui-button primary-action" disabled={busy || !confirm} onClick={() => void noticeAction(n.id, "approve")}><Check size={16}/> Approve task</button>
          <button className="ui-button" onClick={() => setReview(null)}>Cancel</button>
        </div>}
      </article>)}
    </section>}
    {tab === "jobs" && <section className="ui-panel mt-5 space-y-4">
      <div className="panel-heading"><h2 className="section-title"><Clock size={19}/> Scheduled jobs</h2>
        <button className="ui-button primary-action" onClick={() => setEdit(fresh("morning"))}><Plus size={16}/> New</button></div>
      <p className="text-sm text-muted"><ShieldCheck size={16} className="inline"/> Observe reports patterns. Recommend adds advice. Execute offers tasks for explicit approval.</p>
      {!jobs.length && <p className="text-muted">Create a briefing, review or monitoring job to get started.</p>}
      {jobs.map(j => <article key={j.id} className="record-row"><h3 className="font-semibold">{j.name}</h3>
        <p className="text-sm text-muted">{names[j.kind]} · {pretty(j.permission)} · {j.enabled ? "Enabled" : "Paused"}</p>
        <p className="text-sm text-muted">Next run {stamp(j.next_run_at)}</p>
        {j.last_error && <p role="alert" className="chat-error">{j.last_error} Retries: {j.failures}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <button className="ui-button" onClick={() => setEdit(j)}><Settings2 size={15}/> Edit</button>
          <button className="ui-button" disabled={busy} onClick={() => void save({ ...j, enabled: !j.enabled })}>
            {j.enabled ? <Pause size={15}/> : <Play size={15}/>} {j.enabled ? "Pause" : "Enable"}</button>
          {j.enabled && <button className="ui-button" disabled={busy} onClick={() => void run(async () => {
            await api("/" + j.id + "/run", "POST", { user_id, confirmed: true }); await load();
          })}>Queue run</button>}
          <button className="ui-button" onClick={() => void run(async () => {
            setHistory({ id: j.id, runs: await api("/" + j.id + "/runs?user_id=" + user_id) });
          })}><History size={15}/> Runs</button>
        </div>
        {history?.id === j.id && <div aria-label="Automation run history" className="mt-2 text-sm text-muted">{history.runs.length ? history.runs.map(r =>
          <p key={r.id}>{stamp(r.finished_at)} · {r.notification_count} notifications</p>) : "No completed runs."}</div>}
      </article>)}
    </section>}
    {edit && <section className="ui-panel mt-5 space-y-4 form-stack">
      <div className="panel-heading"><h2 className="section-title">{edit.id ? "Edit automation" : "New automation"}</h2>
        <button className="icon-button" aria-label="Close editor" onClick={() => setEdit(null)}><X size={18}/></button></div>
      {!edit.id && <label>Type<select value={edit.kind} onChange={e => setEdit(fresh(e.target.value as Kind))}>
        {kinds.map(k => <option key={k} value={k}>{names[k]}</option>)}</select></label>}
      <label>Name<input value={edit.name} onChange={e => update({ name: e.target.value })}/></label>
      <label>Permission<select value={edit.permission} onChange={e => update({ permission: e.target.value as Permission })}>
        {(["observe", "recommend", "execute"] as const).map(p => <option key={p} value={p}>{pretty(p)}</option>)}</select></label>
      <p className="text-sm text-muted">Execute can create a planning task only after you approve its details in the inbox.</p>
      <label>Timezone<input value={edit.config.timezone} onChange={e => config({ timezone: e.target.value })}/></label>
      {edit.kind === "monitor" ? <>
        {timeInput("Interval (minutes)", "interval_minutes", 15, 1440)}
        <fieldset className="context-areas"><legend>Checks</legend>{checks.map(c => <label key={c}><input type="checkbox"
          checked={edit.config.checks.includes(c)} onChange={e => config({ checks: e.target.checked ?
            [...edit.config.checks, c] : edit.config.checks.filter(x => x !== c) })}/> {pretty(c)}</label>)}</fieldset>
        {timeInput("Deadline window (days)", "deadline_days", 1, 30)}
        {timeInput("Subject inactivity (days)", "neglect_days", 1, 60)}
        {timeInput("Goal stall window (days)", "stall_days", 1, 90)}
        {timeInput("Daily workload limit (minutes)", "workload_minutes", 30, 1440)}
      </> : <>
        <label>Local time<input type="time" value={String(edit.config.hour).padStart(2, "0") + ":" + String(edit.config.minute).padStart(2, "0")}
          onChange={e => { const [hour, minute] = e.target.value.split(":").map(Number); config({ hour, minute }); }}/></label>
        {edit.kind === "weekly" && <label>Weekday<select value={edit.config.weekday} onChange={e => config({ weekday: Number(e.target.value) })}>
          {days.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></label>}
      </>}
      <label><input type="checkbox" checked={edit.enabled} onChange={e => update({ enabled: e.target.checked })}/> Enable scheduled runs</label>
      <button className="ui-button primary-action" disabled={busy} onClick={() => void save(edit)}>Save automation</button>
    </section>}
    <p className="mt-4 text-sm text-muted">Scheduled runs require the separate automation worker to be running.</p>
  </div>;
}
