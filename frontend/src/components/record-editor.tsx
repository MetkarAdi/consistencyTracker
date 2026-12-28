"use client";
import { useCallback, useEffect, useState } from "react";
import { WORKSPACE_USER_ID } from "@/lib/analytics-api";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState } from "@/components/ui/structure";
import { Plus, Pencil, Archive, Database } from "lucide-react";
type Fields = Record<string, string>;
type Row = Record<string, unknown> & { id: number };
const groups: Record<string, string[]> = {
  office: ["office_projects", "office_tasks", "office_activity_logs", "skills"],
  university: ["subjects", "topics", "exams", "study_sessions", "materials", "practice_records"],
  fitness: ["fitness_profiles", "equipment", "exercises", "workouts", "workout_sets", "fitness_metrics", "restrictions"],
  planner: ["planning_tasks", "plan_versions", "schedule_blocks", "planning_constraints", "availability", "commitments"],
  analytics: ["daily_logs", "activity_events", "weekly_reviews", "ai_runs", "recommendations", "feedback"],
  settings: ["profiles", "settings"]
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
  const userId = WORKSPACE_USER_ID;
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [formOpen, setFormOpen] = useState(true);
  const [archiveId, setArchiveId] = useState<number | null>(null);
  const [references, setReferences] = useState<Record<string, Row[]>>({});
  useEffect(() => {
    const requested = new URLSearchParams(window.location.search).get("record");
    if (requested && resources.includes(requested)) setResource(requested);
    // Resource groups are constant for each section.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [section]);
  const load = useCallback(async () => {
    try {
      const result = await request(`/${resource}?user_id=${userId}`) as Row[];
      setRows(result);
    } catch (e) { setMessage(String(e)); }
  }, [resource, userId]);
  useEffect(() => { request("/metadata").then(setMetadata).catch(e => setMessage(String(e))); }, []);
  useEffect(() => { setRows([]); setEditing(null); setValues({}); void load(); }, [load]);
  const fields = metadata[resource] ?? {};
  useEffect(() => {
    let live = true;
    const targets = [...new Set(Object.values(metadata[resource] ?? {})
      .filter(kind => kind.startsWith("ref:")).map(kind => kind.slice(4)))];
    void Promise.all(targets.map(async target => {
      const rows = await request(`/${target}?user_id=${userId}`) as Row[];
      return [target, rows] as const;
    })).then(entries => { if (live) setReferences(Object.fromEntries(entries)); })
      .catch(() => { if (live) setReferences({}); });
    return () => { live = false; };
  }, [metadata, resource, userId]);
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
      if (!editing) body.user_id = Number(userId);
      await request(`/${resource}${editing ? `/${editing}` : ""}`, editing ? "PATCH" : "POST", body);
      setEditing(null); setValues({}); setMessage("Saved."); await load();
    } catch (e) { setMessage(String(e)); } finally { setBusy(false); }
  }
  async function action(id: number, approve = false) {
    try {
      await request(approve ? `/plan-approval/${id}` : `/${resource}/${id}`, approve ? "POST" : "DELETE");
      setMessage(approve ? "Plan approved." : "Archived."); await load();
    } catch (e) { setMessage(String(e)); }
  }
  const inputClass = "w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm";
  return <section id="records" className="mt-8 space-y-4">
    <div className="panel-heading flex-wrap">
      <div><p className="eyebrow">Workspace data</p><h2 className="section-title"><Database size={19}/> Records</h2></div>
      <button className="ui-button primary-action" onClick={() => { setEditing(null); setValues({}); setFormOpen(true); }}><Plus size={16}/> New record</button>
    </div>
    <div className="flex flex-wrap items-center gap-3">
      <label className="flex items-center gap-2 text-sm font-medium">Record type <select value={resource} onChange={e => { setMessage(""); setResource(e.target.value); setFormOpen(true); }}>
        {resources.map(r => <option key={r} value={r}>{label(r)}</option>)}
      </select></label>
    </div>
    {formOpen && <form onSubmit={save} className="ui-panel form-stack">
      <h3 className="mb-4 text-base font-semibold">{editing ? "Edit record" : "New " + label(resource).toLowerCase().replace(/s$/, "")}</h3>
      <div className="grid gap-4 sm:grid-cols-2">{Object.entries(fields).map(([key, kind]) =>
        <div key={key} className="record-field text-sm"><label htmlFor={"record-field-" + key}>{label(key)}</label>
          {kind.startsWith("ref:") ? <select id={"record-field-" + key} className={inputClass} value={values[key] ?? ""} required={key !== "parent_id"}
            onChange={e => setValues(v => ({ ...v, [key]: e.target.value }))}>
            <option value="">{key === "parent_id" ? "None" : "Select " + label(kind.slice(4)).replace(/s$/, "")}</option>
            {(references[kind.slice(4)] ?? []).map(row => <option key={row.id} value={row.id}>{String(row.name ?? row.title ?? "#" + row.id)}</option>)}
          </select> : kind === "json" || kind === "text" ? <textarea id={"record-field-" + key} className={inputClass} rows={kind === "json" ? 4 : 3}
            value={values[key] ?? ""} required={key !== "parent_id"} placeholder={kind === "json" ? "{}" : ""}
            onChange={e => setValues(v => ({ ...v, [key]: e.target.value }))}/> :
          kind === "bool" ? <select id={"record-field-" + key} className={inputClass} required value={values[key] ?? ""} onChange={e => setValues(v => ({ ...v, [key]: e.target.value }))}>
            <option value="">Select</option><option value="true">Yes</option><option value="false">No</option>
          </select> : <input id={"record-field-" + key} className={inputClass} value={values[key] ?? ""} required={key !== "parent_id"} disabled={!!editing && resource === "plan_versions" && key === "state"}
            type={kind === "date" ? "date" : kind === "datetime" ? "datetime-local" : kind === "int" || kind === "float" || kind.startsWith("ref:") ? "number" : "text"}
            step={kind === "float" ? "any" : undefined} placeholder={kind === "bool" ? "true or false" : kind === "json" ? "{}" : ""}
            onChange={e => setValues(v => ({ ...v, [key]: e.target.value }))}/>}
        </div>)}</div>
      <div className="mt-5 flex gap-2"><Button disabled={busy || !Object.keys(fields).length}> {editing ? "Save changes" : "Create record"} </Button>
        <Button type="button" variant="outline" onClick={() => { setEditing(null); setValues({}); setFormOpen(false); }}>Cancel</Button></div>
    </form>}
    {message && <p role="status" className="break-words text-sm text-muted">{message}</p>}
    <div className="record-list">{rows.length === 0 && <EmptyState title="No records yet" detail="Create a record above to get started."/>}
      {rows.map(row => <article key={row.id} className="record-row">
        <div className="mb-2 font-semibold">{String(row.title ?? row.name ?? row.display_name ?? "Record #" + row.id)}</div>
        <dl className="mb-3 grid gap-1 text-sm text-muted sm:grid-cols-2">{Object.keys(fields).map(k => <div key={k} className="break-words">{label(k)} · {typeof row[k] === "object" ? JSON.stringify(row[k]) : String(row[k] ?? "")}</div>)}</dl>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => { setFormOpen(true); setEditing(row.id); setValues(Object.fromEntries(Object.keys(fields).map(k => [k, String(typeof row[k] === "object" && row[k] !== null ? JSON.stringify(row[k]) : row[k] ?? "").replace(/(\d{4}-\d\d-\d\dT\d\d:\d\d).*/, "$1")]))); document.getElementById("records")?.scrollIntoView(); }}><Pencil size={14}/> Edit</Button>
          <Button variant="outline" size="sm" onClick={() => setArchiveId(row.id)}><Archive size={14}/> Archive</Button>
          {resource === "plan_versions" && row.state === "draft" && <Button size="sm" onClick={() => void action(row.id, true)}>Approve plan</Button>}
        </div>
      </article>)}</div>
    {archiveId !== null && <ConfirmDialog title="Archive this record?" description="The record will leave this list. Its history will be retained."
      onCancel={() => setArchiveId(null)} onConfirm={() => { const id = archiveId; setArchiveId(null); void action(id); }}/>}
  </section>;
}
