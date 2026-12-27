"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { CalendarDays, BriefcaseBusiness, GraduationCap, Activity, Sparkles, BarChart3 } from "lucide-react";
import { analyticsApi, query, useWorkspace, WorkspaceInput, percent } from "@/lib/analytics-api";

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
const card = "rounded-2xl border border-stone-200 bg-white p-5";
export function Dashboard() {
  const { user, changeUser, zone } = useWorkspace();
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true; setData(null); setError("");
    if (Number(user) > 0) analyticsApi("/dashboard?" + query(user, zone)).then(d => { if (live) setData(d); })
      .catch(e => { if (live) setError(String(e)); });
    return () => { live = false; };
  }, [user, zone]);
  const sections = data ? [
    { title: "Today's schedule", icon: CalendarDays, href: "/planner",
      rows: data.schedule.map(r => [r.start.slice(11,16) + "–" + r.end.slice(11,16) + " · " + r.title, r.area + " · " + r.state]) },
    { title: "Office tasks", icon: BriefcaseBusiness, href: "/office",
      rows: data.office_tasks.map(r => [r.title, r.status || "Open"]) },
    { title: "Study priorities", icon: GraduationCap, href: "/university",
      rows: data.study_priorities.map(r => [r.name, [r.subject, r.exam_date && "Exam " + r.exam_date,
        r.difficulty && "Difficulty " + r.difficulty + "/5"].filter(Boolean).join(" · ")]) },
    { title: "Upcoming exams", icon: GraduationCap, href: "/university",
      rows: data.exams.map(r => [r.title, r.exam_date]) },
    { title: "Upcoming workouts", icon: Activity, href: "/fitness",
      rows: data.workouts.map(r => [r.day, r.exercises.length + " exercises"]) },
    { title: "Pending proposals", icon: Sparkles, href: "/analytics",
      rows: data.pending.map(r => [r.title, r.kind + " · #" + r.id, r.href]) }
  ] : [];
  return <>
    <header className="mb-7 space-y-3"><p className="text-sm font-medium text-accent">Personal workspace</p>
      <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">Dashboard</h1>
      <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-muted">{data?.today ?? "Your daily overview"}</p>
        <WorkspaceInput user={user} changeUser={changeUser}/></div></header>
    {error && <p role="alert" className="mb-4 text-red-700">{error}. Check the workspace user ID in Settings.</p>}
    {!data && !error && <p>Loading workspace…</p>}
    {data && <>
      <div className="mb-6 grid gap-3 sm:grid-cols-3">
        {[["Planned blocks completed", data.today_metrics.schedule.completed + " / " + data.today_metrics.schedule.planned],
          ["Study time", data.today_metrics.study.minutes + " min"],
          ["Active day rate", percent(data.today_metrics.consistency.rate)]].map(([label, value]) =>
          <div key={label} className="rounded-2xl bg-green-100 p-5"><p className="text-sm text-green-900">{label}</p>
            <p className="mt-2 text-2xl font-semibold">{value}</p></div>)}
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{sections.map(({ title, icon: Icon, href, rows }) =>
        <section key={title} className={card}><div className="mb-4 flex items-center gap-2 text-accent"><Icon size={20}/>
          <h2 className="font-semibold text-ink">{title}</h2></div>
          {rows.length ? <ul className="space-y-3">{rows.slice(0,6).map(([label, sub, target], i) =>
            <li key={i}><Link className="text-sm font-medium hover:underline" href={target || href}>{label}</Link>
              {sub && <p className="text-xs text-muted">{sub}</p>}</li>)}</ul> : <p className="text-sm text-muted">No records yet.</p>}
          <Link className="mt-4 inline-block text-sm text-accent hover:underline" href={href}>Open workspace</Link>
        </section>)}</div>
      <Link href="/analytics" className="mt-6 inline-flex items-center gap-2 rounded-xl bg-accent px-4 py-2 text-sm text-white"><BarChart3 size={17}/> View analytics</Link>
    </>}
  </>;
}
