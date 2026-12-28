"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Activity, Bot, ClipboardCheck, History, Radar, RotateCcw, Workflow, ArrowUpRight, Lightbulb } from "lucide-react";
import { workspaceApi, workspaceChanged } from "@/lib/workspace-api";

type Agent = { key: string; actor: string; status: string; summary: string; created_at: string; href: string };
type Pending = { key: string; title: string; actor: string; href: string };
type Pattern = Pending & { description: string; recommendation: string | null };
type Run = { id: number; name: string; finished_at: string; notification_count: number; href: string };
type Change = { id: number; actor: string; source: string; action: string; resource: string; reason: string;
  record_id: string; before: object | null; after: object | null; reversible: boolean; reverted_at: string | null; created_at: string };
type ActivityData = { agents: Agent[]; pending: Pending[]; patterns: Pattern[]; recommendations: Pattern[]; runs: Run[]; changes: Change[]; change_count: number };
const date = (s: string) => s ? new Date(s).toLocaleString() : "";
const tabs = [
  { id: "agents", label: "Agent analyses", icon: Bot },
  { id: "pending", label: "Approvals", icon: ClipboardCheck },
  { id: "patterns", label: "Patterns", icon: Radar },
  { id: "recommendations", label: "Recommendations", icon: Lightbulb },
  { id: "runs", label: "Automation history", icon: Workflow },
  { id: "changes", label: "Change history", icon: History }
] as const;
export function ActivityCentre() {
  const [data, setData] = useState<ActivityData | null>(null);
  const [tab, setTab] = useState<typeof tabs[number]["id"]>("agents");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [nextOffset, setNextOffset] = useState(100);
  const load = () => workspaceApi<ActivityData>("/activity?user_id=1")
    .then(d => { setData(d); setNextOffset(100); }).catch(e => setError(e.message));
  useEffect(() => { void load(); }, []);
  useEffect(() => {
    const match = location.hash.match(/^#change-(\d+)$/);
    const requested = new URLSearchParams(location.search).get("tab");
    if (match) setTab("changes");
    else if (tabs.some(t => t.id === requested)) setTab(requested as typeof tabs[number]["id"]);
  }, []);
  useEffect(() => {
    const match = location.hash.match(/^#change-(\d+)$/);
    if (!match || !data || tab !== "changes") return;
    const id = Number(match[1]);
    if (data.changes.some(c => c.id === id)) {
      document.getElementById("change-" + id)?.scrollIntoView({ block: "center" });
      return;
    }
    let live = true;
    workspaceApi<Change>("/activity/changes/" + id + "?user_id=1").then(c => {
      if (live) setData(d => d ? { ...d, changes: [...d.changes, c] } : d);
    }).catch(e => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [data, tab]);
  async function moreChanges() {
    if (!data) return;
    setBusy(true);
    try {
      const page = await workspaceApi<Change[]>("/activity/changes?user_id=1&offset=" + nextOffset);
      setNextOffset(n => n + page.length);
      setData(d => d ? { ...d, changes: [...d.changes, ...page.filter(c => !d.changes.some(x => x.id === c.id))] } : d);
    } catch (e) { setError(e instanceof Error ? e.message : "Unable to load changes."); } finally { setBusy(false); }
  }
  async function undo(id: number) {
    if (!window.confirm("Revert this change? Later edits and dependent records will prevent reversal.")) return;
    setBusy(true); setError("");
    try { await workspaceApi(`/activity/${id}/revert`, "POST", { user_id: 1, confirmed: true }); await load(); workspaceChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : "Unable to revert."); } finally { setBusy(false); }
  }
  return <div className="centre-page">
    <header className="page-heading"><p className="eyebrow mb-2">Workspace intelligence</p><h1 className="display-title">AI Activity Centre</h1>
      <p className="text-muted mt-2">Review specialist work, recommendations and changes across your workspace.</p></header>
    <div className="centre-stat-grid">{[
      ["Analyses", data?.agents.length], ["Pending approvals", data?.pending.length],
      ["Detected patterns", data?.patterns.length], ["Recorded changes", data?.change_count]
    ].map(([label, count]) => <div className="ui-panel" key={label}><span className="eyebrow">{label}</span><strong className="centre-stat">{count ?? "—"}</strong></div>)}</div>
    <nav className="centre-tabs" aria-label="Activity categories">{tabs.map(({ id, label, icon: Icon }) =>
      <button key={id} className={tab === id ? "selected" : ""} aria-pressed={tab === id} onClick={() => setTab(id)}><Icon size={16}/>{label}</button>)}</nav>
    {error && <p className="text-danger" role="alert">{error}</p>}
    {!data && !error && <p role="status">Loading activity…</p>}
    {data && <section className="ui-panel centre-list">
      {!data[tab].length && <p className="text-muted">No {tabs.find(t => t.id === tab)?.label.toLowerCase()} yet. Activity will appear here as your workspace is used.</p>}
      {tab === "agents" && data.agents.map(a => <article className="centre-entry" key={a.key}>
        <div className="entry-meta"><span className="centre-chip"><Bot size={14}/>{a.actor}</span><span>{a.status} · {date(a.created_at)}</span></div>
        <p>{a.summary}</p><Link href={a.href} className="centre-link">Open source <ArrowUpRight size={14}/></Link></article>)}
      {tab === "pending" && data.pending.map(p => <article className="centre-entry" key={p.key}>
        <div className="entry-meta"><span className="centre-chip">{p.actor}</span><span>Awaiting approval</span></div>
        <h3>{p.title}</h3><Link href={p.href} className="centre-link">Review proposal <ArrowUpRight size={14}/></Link></article>)}
      {tab === "patterns" && data.patterns.map(p => <article className="centre-entry" key={p.key}>
        <div className="entry-meta"><span className="centre-chip"><Radar size={14}/>Automation</span><span>{date((p as Pattern & {created_at: string}).created_at)}</span></div>
        <h3>{p.title}</h3><p>{p.description}</p>{p.recommendation && <p className="text-muted">Recommendation · {p.recommendation}</p>}
        <Link href={p.href} className="centre-link">Open automation <ArrowUpRight size={14}/></Link></article>)}
      {tab === "recommendations" && data.recommendations.map(p => <article className="centre-entry" key={p.key}>
        <div className="entry-meta"><span className="centre-chip"><Lightbulb size={14}/>{p.actor}</span></div>
        <h3>{p.title}</h3><p>{p.description}</p>
        <Link href={p.href} className="centre-link">Review source <ArrowUpRight size={14}/></Link></article>)}
      {tab === "runs" && data.runs.map(r => <article className="centre-entry" key={r.id}><div className="entry-meta"><span className="centre-chip"><Workflow size={14}/>Run</span><span>{date(r.finished_at)}</span></div>
        <h3>{r.name}</h3><p className="text-muted">{r.notification_count} notifications produced</p><Link href={r.href} className="centre-link">View automation <ArrowUpRight size={14}/></Link></article>)}
      {tab === "changes" && data.changes.map(c => <article className="centre-entry" key={c.id} id={"change-" + c.id}>
        <div className="entry-meta"><span className="centre-chip"><Activity size={14}/>{c.actor}</span><span>{date(c.created_at)} · {c.source}</span></div>
        <h3>{c.reason}</h3><p className="text-muted">{c.action} · {c.resource.replaceAll("_", " ")} #{c.record_id}</p>
        <details className="centre-details"><summary>View before and after</summary><div className="diff-grid">
          <div><small>Before</small><pre>{JSON.stringify(c.before, null, 2)}</pre></div>
          <div><small>After</small><pre>{JSON.stringify(c.after, null, 2)}</pre></div></div></details>
        {c.reverted_at ? <p className="text-muted text-sm">Reverted {date(c.reverted_at)}</p> : c.reversible &&
          <button className="ui-button" disabled={busy} onClick={() => void undo(c.id)}><RotateCcw size={15}/>Undo change</button>}
      </article>)}
      {tab === "changes" && nextOffset < data.change_count && <button className="ui-button" disabled={busy}
        onClick={() => void moreChanges()}>Load older changes</button>}
    </section>}
    {error && !data && <button className="ui-button" onClick={() => { setError(""); void load(); }}>Retry</button>}
  </div>;
}
