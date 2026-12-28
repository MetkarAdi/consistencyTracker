"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Activity, ArrowDown, ArrowUp, ArrowUpRight, CalendarDays, CheckCheck, Clock3, GraduationCap, Plus, Settings2, Sparkles, Target } from "lucide-react";
import { analyticsApi, query, useWorkspace, percent } from "@/lib/analytics-api";
import { workspaceApi, openQuickAdd } from "@/lib/workspace-api";
import { EmptyState, PanelHeader } from "@/components/ui/structure";
import { ProgressionSummary } from "@/components/progression-workspace";

type DashboardData = {
  today: string;
  schedule: { id: string; title: string; start: string; end: string; area: string; state: string }[];
  office_tasks: { id: number; title: string; status: string }[];
  study_priorities: { id: number; name: string; subject: string }[];
  exams: { id: number; title: string; exam_date: string }[];
  workouts: { day: string; exercises: unknown[] }[];
  today_metrics: { schedule: { completed: number; planned: number }; study: { minutes: number }; consistency: { rate: number | null } };
};
type Command = { commitments: { id: number; title: string; starts_at: string; ends_at: string }[];
  approvals: { key: string; title: string; href: string }[]; goals: { id: number; objective: string }[] };
type Widget = { id: string; visible: boolean };
type Layout = { widgets: Widget[]; revision: number };
const names: Record<string, string> = { priorities: "Focus queue", commitments: "Commitments", schedule: "Today's schedule",
  progress: "Progress", approvals: "Pending approvals", upcoming: "Coming up", quick_actions: "Quick actions" };
const defaults = Object.keys(names).map(id => ({ id, visible: true }));
const dateLabel = (s: string) => new Date(s + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
const stamp = (s: string) => new Date(s).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

export function Dashboard() {
  const { user, zone } = useWorkspace();
  const [data, setData] = useState<DashboardData | null>(null);
  const [command, setCommand] = useState<Command | null>(null);
  const [layout, setLayout] = useState<Layout>({ widgets: defaults, revision: 0 });
  const [layoutReady, setLayoutReady] = useState(false);
  const [draft, setDraft] = useState<Widget[] | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    let live = true;
    const load = () => {
      setError("");
      Promise.all([analyticsApi("/dashboard?" + query(user, zone)),
        workspaceApi<Command>("/command?user_id=" + user),
        workspaceApi<Layout>("/dashboard-layout?user_id=" + user)])
        .then(([d,c,l]) => { if (live) { setData(d); setCommand(c); setLayout(l); setLayoutReady(true); } })
        .catch(e => { if (live) setError(e.message); });
    };
    load(); window.addEventListener("workspace-changed", load);
    return () => { live = false; window.removeEventListener("workspace-changed", load); };
  }, [user, zone, attempt]);
  function move(index: number, delta: number) {
    if (!draft) return;
    const next = [...draft]; const to = index + delta;
    if (to < 0 || to >= next.length) return;
    [next[index], next[to]] = [next[to], next[index]]; setDraft(next);
  }
  async function save() {
    if (!draft) return;
    setSaving(true); setError("");
    try { const l = await workspaceApi<Layout>("/dashboard-layout", "PUT", { user_id: Number(user), revision: layout.revision, widgets: draft });
      setLayout(l); setDraft(null); }
    catch (e) { setError(e instanceof Error ? e.message : "Unable to save layout."); }
    finally { setSaving(false); }
  }
  const widget = (id: string) => {
    if (!data || !command) return null;
    switch (id) {
      case "priorities": return <section className="ui-panel">
        <PanelHeader title="Focus queue" href="/planner" link="Planner" icon={<CheckCheck size={18}/>}/>
        {[...data.office_tasks.slice(0,4).map(t => ({ key: "o"+t.id, title: t.title, detail: t.status || "Open", href: "/office" })),
          ...data.study_priorities.slice(0,4).map(t => ({ key: "s"+t.id, title: t.name, detail: t.subject, href: "/university" }))].map(r =>
          <Link className="data-row" key={r.key} href={r.href}><span className="row-icon">{r.key.startsWith("o") ? <CheckCheck size={16}/> : <GraduationCap size={16}/>}</span>
            <span className="min-w-0 flex-1"><strong className="block">{r.title}</strong><small className="text-muted">{r.detail}</small></span><ArrowUpRight size={15}/></Link>)}
        {!data.office_tasks.length && !data.study_priorities.length && <EmptyState title="Nothing in the queue" detail="Office tasks and study priorities appear here."/>}
      </section>;
      case "commitments": {
        const today = command.commitments.filter(c => new Date(c.starts_at).toDateString() === new Date().toDateString());
        return <section className="ui-panel"><PanelHeader title="Today's commitments" href="/planner" link="Planner" icon={<CalendarDays size={18}/>}/>
          {today.length ? today.map(c => <Link href="/planner?record=commitments#records" key={c.id} className="data-row">
            <span className="row-icon"><Clock3 size={16}/></span><span><strong className="block">{c.title}</strong><small className="text-muted">{stamp(c.starts_at)}</small></span></Link>) :
            <EmptyState title="No commitments today" detail="Add a commitment to reserve time."/>}</section>;
      }
      case "schedule": return <section className="ui-panel">
        <PanelHeader title="Today's schedule" href="/planner" link="Open planner" icon={<CalendarDays size={18}/>}/>
        {data.schedule.length ? <div className="timeline">{data.schedule.map(b => <div className="timeline-row" key={b.id}>
          <div className="timeline-time">{b.start.slice(11,16)}<span>{b.end.slice(11,16)}</span></div>
          <div className={"timeline-item area-"+b.area}><p className="font-medium">{b.title}</p><p className="text-xs text-muted">{b.area} · {b.state}</p></div></div>)}</div> :
          <EmptyState title="No blocks scheduled" detail="Create a draft in Planner to organize your day." href="/planner" action="Open planner"/>}</section>;
      case "progress": return <section className="ui-panel"><PanelHeader title="Daily progress" href="/analytics" link="Analytics" icon={<Target size={18}/>}/>
        <div className="metric-strip">{[
          ["Blocks completed", data.today_metrics.schedule.completed + " / " + data.today_metrics.schedule.planned],
          ["Study time", data.today_metrics.study.minutes + " min"], ["Consistency", percent(data.today_metrics.consistency.rate)]
        ].map(([label,value]) => <div className="metric-cell" key={label}><span className="eyebrow">{label}</span><div className="metric-value">{value}</div></div>)}</div>
        {command.goals.map(g => <Link key={g.id} href="/context" className="data-row"><span className="row-icon"><Target size={16}/></span>{g.objective}</Link>)}
        <ProgressionSummary/></section>;
      case "approvals": return <section className="ui-panel"><PanelHeader title="Pending approvals" href="/activity-centre" link="Activity centre" icon={<Sparkles size={18}/>}/>
        {command.approvals.length ? command.approvals.map(p => <Link className="data-row" key={p.key} href={p.href}><span className="row-icon"><Sparkles size={16}/></span>{p.title}<ArrowUpRight size={15}/></Link>) :
          <EmptyState title="No pending approvals" detail="Proposals awaiting your review will appear here."/>}</section>;
      case "upcoming": return <section className="ui-panel"><PanelHeader title="Coming up" href="/university" link="University" icon={<CalendarDays size={18}/>}/>
        {data.exams.slice(0,4).map(e => <Link className="data-row" key={e.id} href="/university"><span className="row-icon"><GraduationCap size={16}/></span><span>{e.title}<small className="block text-muted">Exam · {e.exam_date}</small></span></Link>)}
        {data.workouts.slice(0,4).map((w,i) => <Link className="data-row" key={i} href="/fitness"><span className="row-icon"><Activity size={16}/></span>Workout · {w.day}</Link>)}
        {!data.exams.length && !data.workouts.length && <EmptyState title="Nothing upcoming" detail="Exams and planned workouts appear here."/>}</section>;
      case "quick_actions": return <section className="ui-panel"><PanelHeader title="Quick add" icon={<Plus size={18}/>}/>
        <div className="centre-actions">{["task","goal","note","study","workout","commitment"].map(k =>
          <button key={k} className="ui-button" onClick={() => openQuickAdd(k)}><Plus size={15}/>{k}</button>)}
          <Link href="/sync#log-activity" className="ui-button">Log activity <ArrowUpRight size={15}/></Link></div></section>;
      default: return null;
    }
  };
  return <div className="centre-page"><header className="page-heading">
    <p className="eyebrow mb-2">{data ? dateLabel(data.today) : "Personal workspace"}</p>
    <h1 className="display-title">Daily command centre</h1><p className="text-muted mt-2">Priorities, commitments and progress for your day.</p>
    <div className="centre-actions mt-4"><button className="ui-button" disabled={!layoutReady || saving} onClick={() => setDraft(draft ? null : layout.widgets)}><Settings2 size={16}/>{draft ? "Cancel customization" : "Customize widgets"}</button>
      <button className="ui-button primary-action" onClick={() => openQuickAdd()}><Plus size={16}/>Quick add</button></div></header>
    {error && <p role="alert" className="text-danger">{error} <button className="ui-button" onClick={() => setAttempt(a => a+1)}>Reload</button></p>}
    {draft && <section className="ui-panel centre-list"><h2>Arrange widgets</h2>
      {draft.map((w,i) => <div className="widget-control" key={w.id}><label><input type="checkbox" checked={w.visible}
        onChange={e => setDraft(draft.map(x => x.id === w.id ? { ...x, visible: e.target.checked } : x))}/> {names[w.id]}</label>
        <span><button className="icon-button" aria-label={"Move "+names[w.id]+" up"} disabled={i === 0} onClick={() => move(i,-1)}><ArrowUp size={16}/></button>
          <button className="icon-button" aria-label={"Move "+names[w.id]+" down"} disabled={i === draft.length-1} onClick={() => move(i,1)}><ArrowDown size={16}/></button></span></div>)}
      <div className="centre-actions"><button className="ui-button primary-action" disabled={saving} onClick={() => void save()}>Save layout</button>
        <button className="ui-button" onClick={() => setDraft(defaults)}>Reset to default</button></div></section>}
    {!data && !error && <p role="status">Loading your workspace…</p>}
    {data && <div className="dashboard-grid">{layout.widgets.filter(w => w.visible).map(w => <div key={w.id}>{widget(w.id)}</div>)}</div>}
  </div>;
}
