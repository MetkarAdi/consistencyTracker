"use client";
import { useCallback, useEffect, useState } from "react";
import { Brain, Target, Plus, Pencil, Archive, Check, History, Link2, X } from "lucide-react";
import { WORKSPACE_USER_ID } from "@/lib/analytics-api";

type Area = "office" | "academic" | "fitness" | "planning" | "personal";
type FactValues = { category: string; content: string; certainty: string; areas: Area[]; source: string | null };
type Milestone = { id: string; title: string; deadline: string | null; complete: boolean };
type Link = { resource: string; record_id: string };
type GoalValues = { objective: string; reason: string; areas: Area[]; deadline: string | null; priority: number;
  status: string; progress_mode: string; target_value: number; unit: string; manual_progress: number;
  milestones: Milestone[]; links: Link[] };
type Fact = FactValues & { id: number; revision: number; archived_at: string | null };
type Goal = GoalValues & { id: number; revision: number; progress: { percent: number; total?: number; missing_links: number } };
type Change = { id: number; kind: "fact" | "goal"; operation: string; record_id: number | null;
  base_revision: number | null; values: Record<string, unknown>; previous: Record<string, unknown> | null; state: string; source: string };
type Memory = { conversation_id: number; title: string; revision: number; state: { turns?: unknown[] } };
type Option = Link & { label: string };
type Data = { facts: Fact[]; goals: Goal[]; changes: Change[] };
type Editor = { kind: "fact" | "goal"; id?: number; revision?: number; fact: FactValues; goal: GoalValues };
const areas: Area[] = ["personal", "office", "academic", "fitness", "planning"];
const categories = ["routine", "preference", "commitment", "constraint", "priority", "decision"];
const user = Number(WORKSPACE_USER_ID);
const fresh = (kind: Editor["kind"]): Editor => ({ kind,
  fact: { category: "preference", content: "", certainty: "unknown", areas: ["personal"], source: null },
  goal: { objective: "", reason: "", areas: ["personal"], deadline: null, priority: 3, status: "active",
    progress_mode: "milestones", target_value: 100, unit: "sessions", manual_progress: 0, milestones: [], links: [] } });
const pretty = (s: string) => s.replaceAll("_", " ").replace(/\b\w/g, c => c.toUpperCase());
async function api(path: string, method = "GET", body?: object) {
  const r = await fetch("/api/backend/personal-context" + path, { method, cache: "no-store",
    headers: body ? { "Content-Type": "application/json" } : undefined, body: body ? JSON.stringify(body) : undefined });
  const result = await r.json();
  if (!r.ok) throw Error(typeof result.detail === "string" ? result.detail : "Check the supplied details.");
  return result;
}
function AreaPicker({ value, onChange }: { value: Area[]; onChange: (v: Area[]) => void }) {
  return <fieldset className="context-areas"><legend>Relevant areas</legend>{areas.map(a =>
    <label key={a}><input type="checkbox" checked={value.includes(a)} onChange={e => onChange(
      e.target.checked ? [...value, a] : value.filter(x => x !== a))}/> {pretty(a)}</label>)}</fieldset>;
}
export function PersonalContextWorkspace() {
  const [data, setData] = useState<Data>({ facts: [], goals: [], changes: [] });
  const [options, setOptions] = useState<Option[]>([]);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [tab, setTab] = useState<"facts" | "goals" | "memory" | "changes">("facts");
  useEffect(() => {
    const requested = new URLSearchParams(window.location.search).get("tab");
    if (requested === "facts" || requested === "goals" || requested === "memory" || requested === "changes") setTab(requested);
  }, []);
  const [editor, setEditor] = useState<Editor | null>(null);
  const [review, setReview] = useState<number | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [factConfirmed, setFactConfirmed] = useState(false);
  const [memory, setMemory] = useState<Memory | null>(null);
  const [memoryText, setMemoryText] = useState("");
  const [memoryConfirmed, setMemoryConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const editorRef = useCallback((element: HTMLElement | null) => {
    if (element) element.scrollIntoView({ block: "nearest" });
  }, []);
  const load = useCallback(async () => {
    const q = "?user_id=" + user;
    const [d, o, m] = await Promise.all([api(q), api("/link-options" + q), api("/memories" + q)]);
    setData(d); setOptions(o); setMemories(m);
  }, []);
  useEffect(() => { void load().catch(e => setError(String(e))); }, [load]);
  async function run(fn: () => Promise<void>) {
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(String(e)); } finally { setBusy(false); }
  }
  function editFact(f: Fact) {
    setEditor({ ...fresh("fact"), id: f.id, revision: f.revision, fact: {
      category: f.category, content: f.content, certainty: f.certainty, areas: f.areas, source: f.source } });
  }
  function editGoal(g: Goal) {
    setEditor({ ...fresh("goal"), id: g.id, revision: g.revision, goal: {
      objective: g.objective, reason: g.reason, areas: g.areas, deadline: g.deadline,
      priority: g.priority, status: g.status, progress_mode: g.progress_mode,
      target_value: g.target_value, unit: g.unit, manual_progress: g.manual_progress,
      milestones: g.milestones, links: g.links } });
  }
  function factChange(v: Partial<FactValues>) { setEditor(e => e && ({ ...e, fact: { ...e.fact, ...v } })); }
  function goalChange(v: Partial<GoalValues>) { setEditor(e => e && ({ ...e, goal: { ...e.goal, ...v } })); }
  async function stage(operation: "create" | "update" | "archive", e: Editor) {
    await run(async () => {
      const change = await api("/changes", "POST", { user_id: user, change: { kind: e.kind, operation,
        record_id: operation === "create" ? null : e.id, base_revision: operation === "create" ? null : e.revision,
        values: operation === "archive" ? {} : e.kind === "fact" ? e.fact : e.goal } }) as Change;
      setEditor(null); setTab("changes"); setReview(change.id); setConfirmed(false); setFactConfirmed(false); await load();
    });
  }
  async function decide(id: number, decision: "approve" | "reject") {
    await run(async () => {
      await api("/changes/" + id + "/" + decision, "POST", { user_id: user, confirmed, reviewed_fact: factConfirmed });
      setReview(null); setConfirmed(false); setFactConfirmed(false); await load();
    });
  }
  const selected = data.changes.find(c => c.id === review);
  const needsFact = selected?.kind === "fact" && selected.operation !== "archive" && selected.values.certainty === "confirmed";
  return <div className="context-workspace">
    <header className="page-heading workspace-heading"><div className="workspace-heading-main">
      <span className="workspace-symbol"><Brain size={25}/></span><div><p className="eyebrow">Workspace</p>
        <h1 className="display-title">Personal context</h1>
        <p className="mt-2 text-muted">Manage what your workspace knows and the goals it supports.</p></div></div></header>
    <nav className="section-tabs" aria-label="Personal context sections">
      {(["facts", "goals", "memory", "changes"] as const).map(t => <button key={t} className="ui-button" aria-pressed={tab === t}
        onClick={() => { setTab(t); setEditor(null); }}>{pretty(t)}{t === "changes" && " (" + data.changes.filter(c => c.state === "pending").length + ")"}</button>)}
    </nav>
    {error && <p role="alert" className="chat-error mt-4">{error}</p>}
    {(tab === "facts" || tab === "goals") && <section className="ui-panel mt-5 space-y-4">
      <div className="panel-heading"><h2 className="section-title">{tab === "facts" ? <Brain size={19}/> : <Target size={19}/>}
        {tab === "facts" ? "Context records" : "Goals"}</h2>
        <button className="ui-button primary-action" onClick={() => setEditor(fresh(tab === "facts" ? "fact" : "goal"))}><Plus size={16}/> New</button></div>
      {tab === "facts" ? data.facts.map(f => <article key={f.id} className="record-row">
        <div className="intent-summary"><span>{pretty(f.category)}</span><span>{pretty(f.certainty)}</span>
          {f.archived_at && <span>Archived</span>}</div><p className="my-2">{f.content}</p>
        <p className="text-xs text-muted">{f.areas.map(pretty).join(" · ")} · Revision {f.revision}</p>
        <div className="mt-3 flex gap-2"><button className="ui-button" onClick={() => editFact(f)}><Pencil size={15}/> Edit</button>
          {!f.archived_at && <button className="ui-button" disabled={busy} onClick={() => void stage("archive", { ...fresh("fact"), id: f.id, revision: f.revision })}><Archive size={15}/> Archive</button>}</div>
      </article>) : data.goals.map(g => <article key={g.id} className="record-row">
        <div className="intent-summary"><span>{pretty(g.status)}</span><span>Priority {g.priority}</span></div>
        <h3 className="mt-2 text-lg font-semibold">{g.objective}</h3><p className="text-sm text-muted">{g.reason}</p>
        <p className="text-sm text-muted">{g.areas.map(pretty).join(" · ")}{g.deadline && " · Due " + g.deadline}</p>
        <progress className="mt-3 w-full" max={100} value={g.progress.percent}/><p className="text-sm">
          {g.progress.percent}% · {pretty(g.progress_mode)}{g.progress.missing_links > 0 && " · " + g.progress.missing_links + " unavailable links"}</p>
        {g.milestones.map(m => <p key={m.id} className="text-sm text-muted">{m.complete ? "✓" : "○"} {m.title}</p>)}
        <p className="text-xs text-muted">{g.links.length} linked activities</p>
        <div className="mt-3 flex gap-2"><button className="ui-button" onClick={() => editGoal(g)}><Pencil size={15}/> Edit</button>
          {g.status !== "archived" && <button className="ui-button" disabled={busy} onClick={() => void stage("archive", { ...fresh("goal"), id: g.id, revision: g.revision })}><Archive size={15}/> Archive</button>}</div>
      </article>)}
      {(tab === "facts" ? !data.facts.length : !data.goals.length) && <p className="text-muted">No records yet. Add one to get started.</p>}
    </section>}
    {editor && <section className="ui-panel mt-5 space-y-4 context-editor" ref={editorRef}>
      <div className="panel-heading"><h2 className="section-title">{editor.id ? "Edit" : "New"} {editor.kind}</h2>
        <button className="icon-button" aria-label="Close editor" onClick={() => setEditor(null)}><X size={18}/></button></div>
      {editor.kind === "fact" ? <div className="form-stack space-y-3">
        <label>Category<select value={editor.fact.category} onChange={e => factChange({ category: e.target.value })}>
          {categories.map(c => <option key={c} value={c}>{pretty(c)}</option>)}</select></label>
        <label>Information<textarea value={editor.fact.content} onChange={e => factChange({ content: e.target.value })}/></label>
        <label>Certainty<select value={editor.fact.certainty} onChange={e => factChange({ certainty: e.target.value })}>
          {["unknown", "inferred", "confirmed"].map(c => <option key={c}>{c}</option>)}</select></label>
        <label>Source<input value={editor.fact.source ?? ""} onChange={e => factChange({ source: e.target.value || null })}/></label>
        <AreaPicker value={editor.fact.areas} onChange={v => factChange({ areas: v })}/>
      </div> : <div className="form-stack space-y-3">
        <label>Objective<input value={editor.goal.objective} onChange={e => goalChange({ objective: e.target.value })}/></label>
        <label>Reason<textarea value={editor.goal.reason} onChange={e => goalChange({ reason: e.target.value })}/></label>
        <AreaPicker value={editor.goal.areas} onChange={v => goalChange({ areas: v })}/>
        <div className="field-grid">
          <label>Deadline<input type="date" value={editor.goal.deadline ?? ""} onChange={e => goalChange({ deadline: e.target.value || null })}/></label>
          <label>Priority (1–5)<input type="number" min={1} max={5} value={editor.goal.priority} onChange={e => goalChange({ priority: Number(e.target.value) })}/></label>
          <label>Status<select value={editor.goal.status} onChange={e => goalChange({ status: e.target.value })}>
            {["active", "paused", "completed", "archived"].map(s => <option key={s}>{s}</option>)}</select></label>
          <label>Progress method<select value={editor.goal.progress_mode} onChange={e => goalChange({ progress_mode: e.target.value })}>
            {["milestones", "linked", "manual"].map(s => <option key={s}>{s}</option>)}</select></label>
          {editor.goal.progress_mode === "manual" && <label>Progress (%)<input type="number" min={0} max={100}
            value={editor.goal.manual_progress} onChange={e => goalChange({ manual_progress: Number(e.target.value) })}/></label>}
          {editor.goal.progress_mode === "linked" && <>
            <label>Target<input type="number" min={1} value={editor.goal.target_value} onChange={e => goalChange({ target_value: Number(e.target.value) })}/></label>
            <label>Unit<select value={editor.goal.unit} onChange={e => goalChange({ unit: e.target.value })}>
              {["minutes", "sessions", "tasks"].map(s => <option key={s}>{s}</option>)}</select></label></>}
        </div>
        <h3 className="section-title">Milestones</h3>
        {editor.goal.milestones.map((m, i) => <div key={m.id} className="context-row">
          <input aria-label="Milestone title" placeholder="Milestone title" value={m.title} onChange={e =>
            goalChange({ milestones: editor.goal.milestones.map((x,j) => j === i ? { ...x, title: e.target.value } : x) })}/>
          <input aria-label="Milestone deadline" type="date" value={m.deadline ?? ""} onChange={e =>
            goalChange({ milestones: editor.goal.milestones.map((x,j) => j === i ? { ...x, deadline: e.target.value || null } : x) })}/>
          <label><input type="checkbox" checked={m.complete} onChange={e =>
            goalChange({ milestones: editor.goal.milestones.map((x,j) => j === i ? { ...x, complete: e.target.checked } : x) })}/> Complete</label>
          <button className="icon-button" aria-label="Remove milestone" onClick={() =>
            goalChange({ milestones: editor.goal.milestones.filter((_,j) => j !== i) })}><X size={16}/></button></div>)}
        <button className="ui-button" onClick={() => goalChange({ milestones: [...editor.goal.milestones,
          { id: crypto.randomUUID(), title: "", deadline: null, complete: false }] })}><Plus size={15}/> Add milestone</button>
        <h3 className="section-title"><Link2 size={18}/> Linked tasks & activities</h3>
        <p className="text-sm text-muted">Choose existing records across Office, University and Fitness.</p>
        {editor.goal.links.map((l,i) => <div key={l.resource + l.record_id} className="context-row">
          <span>{options.find(o => o.resource === l.resource && o.record_id === l.record_id)?.label ?? l.resource + " #" + l.record_id}</span>
          <button className="icon-button" aria-label="Remove link" onClick={() => goalChange({ links: editor.goal.links.filter((_,j) => i !== j) })}><X size={16}/></button></div>)}
        <select aria-label="Add linked record" value="" onChange={e => {
          const option = options.find(o => o.resource + ":" + o.record_id === e.target.value);
          if (option && !editor.goal.links.some(l => l.resource === option.resource && l.record_id === option.record_id))
            goalChange({ links: [...editor.goal.links, { resource: option.resource, record_id: option.record_id }] });
        }}><option value="">Select a record</option>{options.map(o =>
          <option key={o.resource + ":" + o.record_id} value={o.resource + ":" + o.record_id}>{pretty(o.resource)} · {o.label}</option>)}</select>
      </div>}
      <button className="ui-button primary-action" disabled={busy} onClick={() => void stage(editor.id ? "update" : "create", editor)}>
        Review change</button>
    </section>}
    {tab === "changes" && <section className="ui-panel mt-5 space-y-4"><h2 className="section-title"><History size={19}/> Change history</h2>
      {data.changes.map(c => <article key={c.id} className="record-row">
        <p className="font-semibold">{pretty(c.operation)} {c.kind} · {pretty(c.state)}</p>
        <p className="text-sm text-muted">#{c.id} · {c.source}</p>
        <button className="ui-button mt-2" onClick={() => { setReview(review === c.id ? null : c.id); setConfirmed(false); setFactConfirmed(false); }}>Inspect</button>
        {review === c.id && <div className="mt-3 space-y-2">
          {c.previous && <><h3>Previous</h3><pre className="overflow-auto text-xs">{JSON.stringify(c.previous, null, 2)}</pre></>}
          <h3>Proposed values</h3><pre className="overflow-auto text-xs">{JSON.stringify(c.values, null, 2)}</pre>
          {c.state === "pending" && <><label><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/> I reviewed this change</label>
            {needsFact && <label><input type="checkbox" checked={factConfirmed} onChange={e => setFactConfirmed(e.target.checked)}/> Confirm as a fact</label>}
            <div className="flex flex-wrap gap-2"><button className="ui-button primary-action" disabled={busy || !confirmed || (!!needsFact && !factConfirmed)}
              onClick={() => void decide(c.id, "approve")}><Check size={16}/> Approve</button>
              <button className="ui-button" disabled={busy || !confirmed} onClick={() => void decide(c.id, "reject")}>Reject</button></div></>}
        </div>}
      </article>)}
      {!data.changes.length && <p className="text-muted">No changes yet.</p>}
    </section>}
    {tab === "memory" && <section className="ui-panel mt-5 space-y-4"><h2 className="section-title"><History size={19}/> Structured conversation memory</h2>
      <p className="text-sm text-muted">Inferences and open questions remain separate from confirmed personal facts.</p>
      {memories.map(m => <article className="record-row" key={m.conversation_id}><h3 className="font-semibold">{m.title}</h3>
        {(m.state.turns ?? []).map((turn, i) => {
          const t = turn as { intent?: string; unknowns?: string[] };
          return <p key={i} className="text-sm text-muted">{t.intent}{!!t.unknowns?.length && " · Open: " + t.unknowns.join(", ")}</p>;
        })}
        <button className="ui-button mt-2" onClick={() => { setMemory(m); setMemoryText(JSON.stringify(m.state, null, 2)); setMemoryConfirmed(false); }}>Inspect & edit</button>
      </article>)}
      {memory && <div className="inset-panel space-y-3"><h3>{memory.title}</h3>
        <textarea aria-label="Structured memory JSON" rows={12} className="w-full font-mono text-sm" value={memoryText}
          onChange={e => { setMemoryText(e.target.value); setMemoryConfirmed(false); }}/>
        <label><input type="checkbox" checked={memoryConfirmed} onChange={e => setMemoryConfirmed(e.target.checked)}/> I reviewed this memory</label>
        <button className="ui-button primary-action" disabled={busy || !memoryConfirmed} onClick={() => void run(async () => {
          await api("/memories/" + memory.conversation_id + "?user_id=" + user, "PUT",
            { revision: memory.revision, state: JSON.parse(memoryText), confirmed: true }); setMemory(null); await load();
        })}>Save memory</button>
      </div>}
      {!memories.length && <p className="text-muted">Conversation memory appears after a chat response.</p>}
    </section>}
  </div>;
}
