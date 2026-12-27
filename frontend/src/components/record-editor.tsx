"use client";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
type Fields = Record<string, string>;
type Row = Record<string, unknown> & { id: number };
const groups: Record<string, string[]> = {
  office: ["office_projects", "office_tasks", "office_activity_logs", "skills"],
  university: ["subjects", "topics", "exams", "study_sessions", "materials", "practice_records"],
  fitness: ["fitness_profiles", "equipment", "exercises", "workouts", "workout_sets", "fitness_metrics", "restrictions"],
  planner: ["planning_tasks", "plan_versions", "schedule_blocks", "planning_constraints", "availability", "commitments"],
  analytics: ["daily_logs", "activity_events", "weekly_reviews", "ai_runs", "recommendations", "feedback"],
  settings: ["users", "profiles", "settings"]
};
const label = (s: string) => s.replaceAll("_", " ").replace(/\b\w/g, c => c.toUpperCase());
const endpoint = "/api/backend/records";
async function request(path: string, method = "GET", body?: object) {
  const response = await fetch(endpoint + path, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  if (!response.ok) throw new Error(`Request failed (${response.status}): ${await response.text()}`);
  return response.json();
}
export function RecordEditor({ section }: { section: string }) {
  const resources = groups[section] ?? [];
  const [resource, setResource] = useState(resources[0]);
  const [metadata, setMetadata] = useState<Record<string, Fields>>({});
  const [rows, setRows] = useState<Row[]>([]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [editing, setEditing] = useState<number | null>(null);
  const [userId, setUserId] = useState("1");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      const result = await request(`/${resource}`) as Row[];
      setRows(result);
    } catch (e) { setMessage(String(e)); }
  }, [resource]);
  useEffect(() => { request("/metadata").then(setMetadata).catch(e => setMessage(String(e))); }, []);
  useEffect(() => { setRows([]); setEditing(null); setValues({}); void load(); }, [load]);
  const fields = metadata[resource] ?? {};
  async function save(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setMessage("");
    try {
      const body: Record<string, unknown> = {};
      for (const [key, kind] of Object.entries(fields)) {
        if (editing && key === "state" && resource === "plan_versions") continue;
        const value = values[key] ?? "";
        if (value === "" && key === "parent_id") { body[key] = null; continue; }
        if (kind === "int" || kind === "float" || kind.startsWith("ref:")) body[key] = value === "" ? null : Number(value);
        else if (kind === "bool") body[key] = value === "true";
        else if (kind === "json") body[key] = JSON.parse(value || "{}");
        else body[key] = value;
      }
      if (!editing && resource !== "users") body.user_id = Number(userId);
      await request(`/${resource}${editing ? `/${editing}` : ""}`, editing ? "PATCH" : "POST", body);
      setEditing(null); setValues({}); setMessage("Saved."); await load();
    } catch (e) { setMessage(String(e)); } finally { setBusy(false); }
  }
  async function action(id: number, approve = false) {
    if (!approve && !window.confirm("Archive this record? Its history will be retained.")) return;
    try {
      await request(approve ? `/plan-approval/${id}` : `/${resource}/${id}`, approve ? "POST" : "DELETE");
      setMessage(approve ? "Plan approved." : "Archived."); await load();
    } catch (e) { setMessage(String(e)); }
  }
  const inputClass = "w-full rounded-lg border border-stone-200 bg-white px-3 py-2 text-sm";
  return <section className="mt-8 space-y-5">
    <div className="flex flex-wrap items-center gap-3">
      <label className="text-sm font-medium">Record type <select className="ml-2 rounded-lg border bg-white p-2" value={resource} onChange={e => { setMessage(""); setResource(e.target.value); }}>
        {resources.map(r => <option key={r} value={r}>{label(r)}</option>)}
      </select></label>
      {resource !== "users" && <label className="text-sm">User ID <input className="ml-2 w-20 rounded-lg border p-2" type="number" min="1" value={userId} onChange={e => setUserId(e.target.value)}/></label>}
    </div>
    <form onSubmit={save} className="rounded-2xl border border-stone-200 bg-white p-5">
      <h2 className="mb-4 text-lg font-semibold">{editing ? "Edit record" : "New record"}</h2>
      <div className="grid gap-4 sm:grid-cols-2">{Object.entries(fields).map(([key, kind]) =>
        <label key={key} className="space-y-1 text-sm"><span>{label(key)}{kind.startsWith("ref:") ? ` (${kind.slice(4)} ID)` : ""}</span>
          <input className={inputClass} value={values[key] ?? ""} required={key !== "parent_id"} disabled={!!editing && resource === "plan_versions" && key === "state"}
            type={kind === "date" ? "date" : kind === "datetime" ? "datetime-local" : kind === "int" || kind === "float" || kind.startsWith("ref:") ? "number" : "text"}
            step={kind === "float" ? "any" : undefined} placeholder={kind === "bool" ? "true or false" : kind === "json" ? "{}" : ""}
            onChange={e => setValues(v => ({ ...v, [key]: e.target.value }))}/>
        </label>)}</div>
      <div className="mt-5 flex gap-2"><Button disabled={busy || !Object.keys(fields).length}> {editing ? "Save changes" : "Create record"} </Button>
        {editing && <Button type="button" variant="outline" onClick={() => { setEditing(null); setValues({}); }}>Cancel</Button>}</div>
    </form>
    {message && <p role="status" className="break-words text-sm text-muted">{message}</p>}
    <div className="space-y-3">{rows.length === 0 && <p className="text-sm text-muted">No records yet.</p>}
      {rows.map(row => <article key={row.id} className="rounded-xl border border-stone-200 bg-white p-4">
        <div className="mb-2 font-semibold">Record #{row.id}</div>
        <dl className="mb-3 grid gap-1 text-sm text-muted">{Object.keys(fields).map(k => <div key={k}>{label(k)} · {typeof row[k] === "object" ? JSON.stringify(row[k]) : String(row[k] ?? "")}</div>)}</dl>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => { setEditing(row.id); setValues(Object.fromEntries(Object.keys(fields).map(k => [k, String(typeof row[k] === "object" && row[k] !== null ? JSON.stringify(row[k]) : row[k] ?? "").replace(/(\d{4}-\d\d-\d\dT\d\d:\d\d).*/, "$1")]))); }}>Edit</Button>
          <Button variant="outline" size="sm" onClick={() => void action(row.id)}>Archive</Button>
          {resource === "plan_versions" && row.state === "draft" && <Button size="sm" onClick={() => void action(row.id, true)}>Approve plan</Button>}
        </div>
      </article>)}</div>
  </section>;
}
