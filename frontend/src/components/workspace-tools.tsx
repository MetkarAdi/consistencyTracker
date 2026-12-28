"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Search, Plus, X, FileText, ArrowUpRight } from "lucide-react";
import { workspaceApi, workspaceChanged } from "@/lib/workspace-api";

type Result = { key: string; kind: string; title: string; excerpt: string; href: string };
type Topic = { id: number; name: string; subject_id: number };
const kinds = ["task", "goal", "note", "study", "workout", "commitment"] as const;
type Kind = typeof kinds[number];
const labels: Record<Kind, string> = { task: "Task", goal: "Goal", note: "Note", study: "Study session", workout: "Workout", commitment: "Commitment" };
function localNow() {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

export function WorkspaceTools() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [mode, setMode] = useState<"search" | "add" | null>(null);
  const [kind, setKind] = useState<Kind>("task");
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Result[]>([]);
  const [searching, setSearching] = useState(false);
  const [topics, setTopics] = useState<Topic[]>([]);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<{ href: string; pending: boolean } | null>(null);
  const open = (next: "search" | "add", requested: string = "task") => {
    setError(""); setSaved(null); setQ(""); setResults([]); setSearching(false);
    setKind(kinds.includes(requested as Kind) ? requested as Kind : "task");
    setFields({ started_at: localNow(), starts_at: localNow(), ends_at: localNow(), duration_minutes: "30", minutes: "30", area: "personal" });
    setMode(next);
  };
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); open("search"); }
    };
    const add = (e: Event) => open("add", (e as CustomEvent<string>).detail);
    const search = () => open("search");
    window.addEventListener("keydown", key); window.addEventListener("workspace-quick-add", add);
    window.addEventListener("workspace-search", search);
    return () => { window.removeEventListener("keydown", key); window.removeEventListener("workspace-quick-add", add); window.removeEventListener("workspace-search", search); };
  }, []);
  useEffect(() => {
    if (mode && !dialog.current?.open) dialog.current?.showModal();
    if (!mode && dialog.current?.open) dialog.current.close();
  }, [mode]);
  useEffect(() => {
    if (mode !== "search" || !q.trim()) { setResults([]); setSearching(false); return; }
    let live = true;
    setSearching(true);
    const timer = setTimeout(() => {
      workspaceApi<Result[]>("/search?user_id=1&q=" + encodeURIComponent(q.trim()))
        .then(r => { if (live) { setResults(r); setError(""); } })
        .catch(e => { if (live) setError(e.message); }).finally(() => { if (live) setSearching(false); });
    }, 250);
    return () => { live = false; clearTimeout(timer); };
  }, [q, mode]);
  useEffect(() => {
    if (mode !== "add" || kind !== "study") return;
    fetch("/api/backend/records/topics?user_id=1", { cache: "no-store" }).then(r => {
      if (!r.ok) throw new Error("Unable to load topics"); return r.json();
    }).then(setTopics).catch(e => setError(e.message));
  }, [mode, kind]);
  const field = (name: string, value: string) => setFields(f => ({ ...f, [name]: value }));
  const input = (name: string, label: string, type = "text", required = true) => <label className="centre-field" key={name}>
    <span>{label}</span><input type={type} required={required} min={type === "number" ? 1 : undefined}
      maxLength={type === "text" ? 255 : undefined} value={fields[name] || ""} onChange={e => field(name, e.target.value)}/></label>;
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try {
      let values: Record<string, unknown>;
      const iso = (k: string) => new Date(fields[k]).toISOString();
      if (kind === "goal") values = { objective: fields.title, reason: fields.reason || "", areas: [fields.area || "personal"], ...(fields.deadline ? { deadline: fields.deadline } : {}) };
      else if (kind === "note") values = { title: fields.title, body: fields.body || "" };
      else if (kind === "task") values = { title: fields.title, duration_minutes: Number(fields.duration_minutes), status: "open" };
      else if (kind === "study") values = { topic_id: Number(fields.topic_id), started_at: iso("started_at"), minutes: Number(fields.minutes) };
      else if (kind === "workout") values = { title: fields.title, started_at: iso("started_at") };
      else values = { title: fields.title, starts_at: iso("starts_at"), ends_at: iso("ends_at") };
      const result = await workspaceApi<{ href: string; pending: boolean }>("/quick-add", "POST", {
        user_id: 1, kind, fields: values, timezone_name: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"
      });
      setSaved(result); workspaceChanged();
    } catch (e) { setError(String(e instanceof Error ? e.message : e)); } finally { setBusy(false); }
  }
  return <dialog ref={dialog} className="centre-dialog" onCancel={e => { e.preventDefault(); setMode(null); }}
    onClick={e => { if (e.target === dialog.current) setMode(null); }}>
    {mode && <div className="centre-dialog-inner">
      <div className="centre-dialog-heading"><h2>{mode === "search" ? "Search workspace" : "Quick add"}</h2>
        <button className="icon-button" aria-label="Close dialog" onClick={() => setMode(null)}><X size={18}/></button></div>
      {mode === "search" ? <>
        <label className="centre-search"><Search size={18}/><input autoFocus placeholder="Search conversations, goals, tasks…" value={q} onChange={e => setQ(e.target.value)}/></label>
        <div className="centre-results" aria-live="polite">
          {!q.trim() && <p className="text-muted text-sm">Search documents, notes and activity history too.</p>}
          {searching && <p className="text-muted">Searching…</p>}
          {!searching && q.trim() && !results.length && !error && <p className="text-muted">No matching records.</p>}
          {results.map(r => <Link key={r.key} href={r.href} className="centre-result" onClick={() => setMode(null)}>
            <FileText size={17}/><span><strong>{r.title}</strong><small>{r.kind} · {r.excerpt}</small></span><ArrowUpRight size={15}/></Link>)}
        </div>
      </> : saved ? <div className="space-y-3"><p role="status">{saved.pending ? "Goal proposal is ready for approval." : "Saved to your workspace."}</p>
        <Link className="ui-button" href={saved.href} onClick={() => setMode(null)}>Open record <ArrowUpRight size={15}/></Link></div> :
        <form onSubmit={submit} className="space-y-3">
          <label className="centre-field"><span>Record type</span><select value={kind} onChange={e => { setKind(e.target.value as Kind); setError(""); }}>
            {kinds.map(k => <option key={k} value={k}>{labels[k]}</option>)}</select></label>
          {kind !== "study" && input("title", kind === "goal" ? "Objective" : "Title")}
          {kind === "note" && <label className="centre-field"><span>Note</span><textarea value={fields.body || ""} onChange={e => field("body", e.target.value)} maxLength={20000}/></label>}
          {kind === "goal" && <>{input("reason", "Reason", "text", false)}{input("deadline", "Deadline", "date", false)}
            <label className="centre-field"><span>Area</span><select value={fields.area} onChange={e => field("area", e.target.value)}>
              {["personal", "office", "academic", "fitness", "planning"].map(a => <option key={a}>{a}</option>)}</select></label>
            <p className="text-muted text-sm">Goals require approval in Personal context.</p></>}
          {kind === "task" && input("duration_minutes", "Duration (minutes)", "number")}
          {kind === "study" && <><label className="centre-field"><span>Topic</span><select required value={fields.topic_id || ""} onChange={e => field("topic_id", e.target.value)}>
            <option value="">Choose a topic</option>{topics.map(t => <option value={t.id} key={t.id}>{t.name}</option>)}</select></label>
            {!topics.length && <Link href="/university#records" onClick={() => setMode(null)} className="text-muted">Add a topic in University first.</Link>}
            {input("minutes", "Study minutes", "number")}</>}
          {(kind === "study" || kind === "workout") && input("started_at", "Started at", "datetime-local")}
          {kind === "commitment" && <>{input("starts_at", "Starts at", "datetime-local")}{input("ends_at", "Ends at", "datetime-local")}</>}
          <button className="ui-button primary-action" disabled={busy}><Plus size={16}/>{busy ? "Saving…" : kind === "goal" ? "Stage for approval" : "Save " + labels[kind].toLowerCase()}</button>
        </form>}
      {error && <p role="alert" className="text-danger mt-3">{error}</p>}
    </div>}
  </dialog>;
}
