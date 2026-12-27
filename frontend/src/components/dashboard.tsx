"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Activity, ArrowUpRight, CalendarDays, CheckCheck, Clock3, GraduationCap, Plus, Sparkles, Target } from "lucide-react";
import { analyticsApi, query, useWorkspace, percent } from "@/lib/analytics-api";
import { EmptyState, PanelHeader } from "@/components/ui/structure";

type DashboardData = {
  today: string;
  schedule: { id: string; title: string; start: string; end: string; area: string; state: string }[];
  office_tasks: { id: number; title: string; status: string }[];
  study_priorities: { id: number; name: string; subject: string; exam_date: string | null; difficulty: number | null; confidence: number | null }[];
  exams: { id: number; title: string; exam_date: string }[];
  workouts: { day: string; exercises: unknown[]; explanation: string }[];
  pending: { id: number; kind: string; title: string; href: string }[];
  today_metrics: { schedule: { completed: number; planned: number }; study: { minutes: number }; consistency: { rate: number | null } };
};
function dateLabel(value: string) {
  return new Date(value + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
}
export function Dashboard() {
  const { user, zone } = useWorkspace();
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true; setData(null); setError("");
    analyticsApi("/dashboard?" + query(user, zone)).then(d => { if (live) setData(d); })
      .catch(e => { if (live) setError(String(e)); });
    return () => { live = false; };
  }, [user, zone, attempt]);
  return <>
    <header className="page-heading flex flex-wrap items-end justify-between gap-4">
      <div><p className="eyebrow mb-2">{data ? dateLabel(data.today) : "Personal workspace"}</p>
        <h1 className="display-title">Dashboard</h1>
        <p className="mt-2 text-muted">Your day at a glance.</p></div>
      <Link className="action-link primary-action" href="/sync#log-activity"><Plus size={17}/> Log activity</Link>
    </header>
    {error && <div className="ui-panel" role="alert"><p className="text-danger">Unable to load your dashboard.</p>
      <p className="mt-1 text-sm text-muted">{error}</p><button className="ui-button mt-3" onClick={() => setAttempt(a => a + 1)}>Try again</button></div>}
    {!data && !error && <p role="status" className="text-muted">Loading your workspace…</p>}
    {data && <div className="space-y-5">
      <div className="metric-strip">
        {[
          { label: "Blocks completed", value: data.today_metrics.schedule.completed + " / " + data.today_metrics.schedule.planned, icon: CheckCheck },
          { label: "Study time", value: data.today_metrics.study.minutes + " min", icon: Clock3 },
          { label: "Consistency", value: percent(data.today_metrics.consistency.rate), icon: Target }
        ].map(({ label, value, icon: Icon }) => <div className="metric-cell" key={label}>
          <div className="mb-2 flex items-center gap-2 text-muted"><Icon size={16}/><span className="eyebrow">{label}</span></div>
          <div className="metric-value">{value}</div>
        </div>)}
      </div>
      <div className="dashboard-grid">
        <section className="ui-panel">
          <PanelHeader title="Today's schedule" href="/planner" link="Open planner" icon={<CalendarDays size={18}/>}/>
          {data.schedule.length ? <div className="timeline">{data.schedule.map(block =>
            <div className="timeline-row" key={block.id}>
              <div className="timeline-time">{block.start.slice(11,16)}<span>{block.end.slice(11,16)}</span></div>
              <div className="timeline-item"><p className="font-medium">{block.title}</p>
                <p className="mt-1 text-xs text-muted">{block.area} · {block.state}</p></div>
            </div>)}</div> : <EmptyState title="No blocks scheduled" detail="Create a draft in Planner to organize your day." href="/planner" action="Open planner"/>}
        </section>
        <section className="ui-panel">
          <PanelHeader title="Quick actions" icon={<Plus size={18}/>}/>
          <div className="quick-actions">
            {[["Add office task", "/office?record=office_tasks#records", CheckCheck],
              ["Log study session", "/university#record-progress", GraduationCap],
              ["Record workout", "/fitness#record-progress", Activity]].map(([label, href, Icon]) => {
                const ActionIcon = Icon as typeof Activity;
                return <Link key={String(href)} href={String(href)}><ActionIcon size={17}/><span>{String(label)}</span><ArrowUpRight size={15}/></Link>;
              })}
          </div>
        </section>
      </div>
      <div className="dashboard-grid">
        <section className="ui-panel">
          <PanelHeader title="Focus queue" href="/office" link="Office" icon={<CheckCheck size={18}/>}/>
          {[...data.office_tasks.slice(0,4).map(t => ({ key: "o" + t.id, title: t.title, detail: t.status || "Open", href: "/office" })),
            ...data.study_priorities.slice(0,4).map(t => ({ key: "s" + t.id, title: t.name, detail: t.subject, href: "/university" }))].map(r =>
            <Link className="data-row" key={r.key} href={r.href}><span className="row-icon">{r.key.startsWith("o") ? <CheckCheck size={16}/> : <GraduationCap size={16}/>}</span>
              <span className="min-w-0 flex-1"><span className="block font-medium">{r.title}</span><span className="text-xs text-muted">{r.detail}</span></span>
              <ArrowUpRight size={15} className="text-muted"/></Link>)}
          {!data.office_tasks.length && !data.study_priorities.length && <EmptyState title="Nothing in the queue" detail="Office tasks and study priorities will appear here."/>}
        </section>
        <section className="ui-panel">
          <PanelHeader title="Coming up" href="/university" link="University" icon={<CalendarDays size={18}/>}/>
          {data.exams.slice(0,4).map(e => <Link className="data-row" key={e.id} href="/university">
            <span className="row-icon"><GraduationCap size={16}/></span><span><span className="block font-medium">{e.title}</span><span className="text-xs text-muted">Exam · {e.exam_date}</span></span></Link>)}
          {data.workouts.slice(0,4).map((w,i) => <Link className="data-row" key={i} href="/fitness">
            <span className="row-icon"><Activity size={16}/></span><span><span className="block font-medium">Workout</span><span className="text-xs text-muted">{w.day} · {w.exercises.length} exercises</span></span></Link>)}
          {!data.exams.length && !data.workouts.length && <EmptyState title="Nothing upcoming" detail="Exams and workouts will appear here when planned."/>}
        </section>
      </div>
      <section className="ui-panel">
        <PanelHeader title="Pending proposals" href="/analytics" link="Analytics" icon={<Sparkles size={18}/>}/>
        {data.pending.length ? data.pending.map(p => <Link className="data-row" key={p.kind + p.id} href={p.href || "/analytics"}>
          <span className="row-icon"><Sparkles size={16}/></span><span><span className="block font-medium">{p.title}</span><span className="text-xs text-muted">{p.kind} · Needs review</span></span>
        </Link>) : <EmptyState title="No pending proposals" detail="Generated plans and recommendations stay here until reviewed."/>}
      </section>
    </div>}
  </>;
}
