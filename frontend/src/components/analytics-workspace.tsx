"use client";
import { useEffect, useState } from "react";
import { BarChart3, CalendarRange, ClipboardCheck, RefreshCw } from "lucide-react";
import { analyticsApi, localDate, useWorkspace } from "@/lib/analytics-api";
import { runWork } from "@/lib/work-queue";
import { AnalyticsChart, colors } from "@/components/analytics-charts";
import { ProgressionSummary } from "@/components/progression-workspace";

type Totals = { planned_minutes: number; actual_minutes: number; actual_blocks_logged: number; blocks: number; completed: number; unlogged: number;
  postponed: number; deadline_misses: number; study_minutes: number; office_minutes: number; fitness_minutes: number;
  workouts: number; volume_kg: number; sets_with_load: number; sets_without_load: number; active_days: number;
  elapsed_days: number; consistency: number | null; goal_completions: number; milestone_completions: number };
type Bucket = Totals & { day: string };
type Topic = { id: number; name: string; subject_id: number; minutes: number; status: string };
type Subject = { id: number; name: string; minutes: number; topics: Topic[] };
type Goal = { id: number; objective: string; status: string; percent: number; milestones: number; completed_milestones: number };
type Insight = { start: string; end: string; today: string; totals: Totals; previous: Totals; previous_start: string;
  previous_end: string; buckets: Bucket[]; subjects: Subject[]; goals: Goal[];
  strength: { exercise_id: number; name: string; day: string; kg: number }[];
  postponements: { title: string; from?: string; to?: string; day: string; kind: string }[] };
type Suggestion = { id: string; title: string; evidence: string; action: string };
type Finding = { id: string; kind: string; text: string };
type Report = { start: string; end_exclusive: string; previous_start: string; previous_end_exclusive: string;
  findings: Finding[]; suggestions: Suggestion[] };
type Review = { id: number; week_start: string; state: string; metrics: { report?: Report; review_candidates?: Suggestion[] };
  suggestions: Suggestion[]; provider: string | null };
type Group = "day" | "week" | "month";
const series = (key: string, label: string, color: string) => ({ key, label, color });
const shift = (day: string, n: number) => {
  const d = new Date(day + "T12:00:00Z"); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10);
};
const fmt = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 1 });
const hours = (n: number) => fmt(n / 60);

export function AnalyticsWorkspace() {
  const { user, zone } = useWorkspace();
  const [end, setEnd] = useState(localDate);
  const [start, setStart] = useState(() => shift(localDate(), -27));
  const [group, setGroup] = useState<Group>("week");
  const [data, setData] = useState<Insight | null>(null);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [selected, setSelected] = useState<Review | null>(null);
  const [chosen, setChosen] = useState<string[]>([]);
  const [confirmed, setConfirmed] = useState(false);
  const [ai, setAi] = useState(true);
  const [subject, setSubject] = useState<number | null>(null);
  const [exercise, setExercise] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  const valid = !!start && !!end && start <= end && (new Date(end).getTime()-new Date(start).getTime()) <= 365*86400000;
  useEffect(() => {
    let live = true;
    setData(null); setError(""); setSelected(null);
    if (!valid) { setError("Choose an inclusive date range of up to 366 days."); return; }
    const q = "user_id=" + user + "&timezone_name=" + encodeURIComponent(zone) + "&start=" + start + "&end=" + end + "&group=" + group;
    Promise.all([analyticsApi("/insights?" + q), analyticsApi("/reviews?user_id=" + user)])
      .then(([d,r]) => { if (live) { setData(d); setReviews(r); } })
      .catch(e => { if (live) setError(String(e)); });
    return () => { live = false; };
  }, [user, zone, start, end, group, valid, reload]);
  function preset(days: number) {
    const today = localDate(); setEnd(today); setStart(shift(today, 1-days)); setGroup(days <= 7 ? "day" : days <= 30 ? "week" : "month");
  }
  function selectReview(r: Review) { setSelected(r); setChosen(r.suggestions.map(s => s.id)); setConfirmed(false); }
  async function action(fn: () => Promise<void>) {
    setBusy(true); setError(""); try { await fn(); } catch (e) { setError(String(e)); } finally { setBusy(false); }
  }
  function createReport() {
    void action(async () => {
      const r = await runWork<Review>("analytics.report", Number(user), { week: end, timezone: zone, use_ai: ai });
      setReviews(old => [r, ...old]); selectReview(r);
    });
  }
  function saveReview() {
    if (!selected) return;
    void action(async () => {
      const r = await analyticsApi("/reviews/" + selected.id + "/edit", { user_id: Number(user), suggestion_ids: chosen }) as Review;
      setReviews(old => old.map(x => x.id === r.id ? r : x)); selectReview(r);
    });
  }
  function decide(decision: "approve" | "reject") {
    if (!selected || !confirmed) return;
    void action(async () => {
      const r = await analyticsApi("/reviews/" + selected.id + "/" + decision, { user_id: Number(user), confirmed: true }) as Review;
      setReviews(old => old.map(x => x.id === r.id ? r : x)); selectReview(r);
    });
  }
  const activeSubject = data?.subjects.find(s => s.id === subject) ?? data?.subjects[0];
  const exercises = [...new Map((data?.strength ?? []).map(s => [s.exercise_id, s.name])).entries()];
  const activeExercise = exercises.some(([id]) => id === exercise) ? exercise : exercises[0]?.[0];
  const buckets = data?.buckets ?? [];
  const changed = !!selected && JSON.stringify(chosen) !== JSON.stringify(selected.suggestions.map(s => s.id));
  return <div className="workspace-page category-analytics space-y-5">
    <header className="page-heading workspace-heading"><div className="workspace-heading-main">
      <span className="workspace-symbol"><BarChart3 size={25}/></span><div><p className="eyebrow">Workspace</p>
        <h1 className="display-title">Analytics</h1><p className="mt-2 text-muted">Explore recorded activity and progress.</p></div></div>
      <div className="analytics-filters mt-4 flex flex-wrap items-end gap-3">
        <CalendarRange size={18} className="text-muted"/>
        <label>From<input aria-label="Start date" type="date" value={start} onChange={e => setStart(e.target.value)}/></label>
        <label>Through<input aria-label="End date" type="date" value={end} onChange={e => setEnd(e.target.value)}/></label>
        <label>Group<select aria-label="Chart grouping" value={group} onChange={e => setGroup(e.target.value as Group)}>
          <option value="day">Daily</option><option value="week">Weekly</option><option value="month">Monthly</option></select></label>
        {[7,30,90].map(n => <button className="ui-button" key={n} onClick={() => preset(n)}>Last {n} days</button>)}
        <button className="ui-button" aria-label="Refresh analytics" onClick={() => setReload(n => n+1)}><RefreshCw size={16}/></button>
      </div>
    </header>
    {error && <p role="alert" className="chat-error">{error}</p>}
    {!data && valid && !error && <p role="status" className="text-muted">Loading analytics…</p>}
    <ProgressionSummary detailed/>
    {data && <>
      <section className="ui-panel space-y-3"><h2 className="section-title">Period comparison</h2>
        <p className="text-sm text-muted">Compared with {data.previous_start} through {data.previous_end}. Current periods may be incomplete.</p>
        <div className="analytics-metrics">{[
          ["Study hours", data.totals.study_minutes/60, data.previous.study_minutes/60],
          ["Office hours", data.totals.office_minutes/60, data.previous.office_minutes/60],
          ["Training days", data.totals.workouts, data.previous.workouts],
          ["Active days", data.totals.active_days, data.previous.active_days]
        ].map(([label, current, previous]) => {
          const delta = Number(current)-Number(previous);
          return <div key={String(label)}><p className="eyebrow">{label}</p><p className="metric-value">{fmt(Number(current))}</p>
            <p className="text-xs text-muted">{delta > 0 ? "+" : ""}{fmt(delta)} vs prior period</p></div>;
        })}</div>
      </section>
      <div className="analytics-chart-grid">
        <AnalyticsChart title="Planned vs actual hours" description="Actual is time recorded against approved schedule blocks."
          data={buckets.map(b => ({ day: b.day, planned: +(b.planned_minutes/60).toFixed(2),
          actual: b.actual_blocks_logged ? +(b.actual_minutes/60).toFixed(2) : null }))}
          series={[series("planned","Planned",colors.muted), series("actual","Recorded actual",colors.cyan)]} unit="h"/>
        <AnalyticsChart title="Activity hours" description="Recorded study, office and fitness time. Some workout records do not include duration."
          data={buckets.map(b => ({ day: b.day, study: +(b.study_minutes/60).toFixed(2), office: +(b.office_minutes/60).toFixed(2),
            fitness: b.fitness_minutes ? +(b.fitness_minutes/60).toFixed(2) : null }))}
          series={[series("study","Study",colors.purple), series("office","Office",colors.green),
            series("fitness","Fitness",colors.amber)]} stacked unit="h"/>
        <AnalyticsChart title="Consistency trend" description="Share of elapsed days with recorded activity or a completed block."
          data={buckets.map(b => ({ day: b.day, rate: b.consistency === null ? null : Math.round(b.consistency*1000)/10 }))}
          series={[series("rate","Active days",colors.cyan)]} kind="line" unit="%" allowZero/>
        <AnalyticsChart title="Training frequency" description="Distinct days with recorded training."
          data={buckets.map(b => ({ day: b.day, workouts: b.workouts }))}
          series={[series("workouts","Training days",colors.green)]}/>
        <AnalyticsChart title="Workout volume" description={data.totals.sets_without_load + " sets lack external load. Volume includes recorded loads only."}
          data={buckets.map(b => ({ day: b.day, volume: b.sets_with_load ? Math.round(b.volume_kg*10)/10 : null }))}
          series={[series("volume","Volume",colors.amber)]} unit="kg"/>
        <AnalyticsChart title="Postponed and missed targets" description="Postponed includes later placements and explicitly deferred tasks. Unlogged blocks may have been completed."
          data={buckets.map(b => ({ day: b.day, postponed: b.postponed, unlogged: b.unlogged, deadlines: b.deadline_misses }))}
          series={[series("postponed","Postponed",colors.purple), series("unlogged","Ended unlogged",colors.muted),
            series("deadlines","Deadline missed",colors.amber)]}/>
      </div>
      <section className="ui-panel space-y-3"><div className="panel-heading"><h2 className="section-title">Study by subject and topic</h2>
        {!!data.subjects.length && <select aria-label="Subject" value={activeSubject?.id ?? ""} onChange={e => setSubject(Number(e.target.value))}>
          {data.subjects.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}</div>
        {!!data.subjects.length && <AnalyticsChart title="Subject study time" category="Subject"
          data={data.subjects.map(s => ({ day: s.name, hours: +(s.minutes/60).toFixed(2) }))}
          series={[series("hours","Study",colors.purple)]} unit="h"/>}
        {!!data.subjects.length && <AnalyticsChart title="Topic completion by subject" category="Subject"
          data={data.subjects.map(s => ({ day: s.name, complete: s.topics.filter(t => t.status === "complete").length,
            total: s.topics.length }))}
          series={[series("complete","Complete",colors.green), series("total","Total topics",colors.muted)]}/>}
        {activeSubject ? <><p className="text-sm text-muted">{activeSubject.name} · {hours(activeSubject.minutes)} hours ·
          {" "}{activeSubject.topics.filter(t => t.status === "complete").length} / {activeSubject.topics.length} topics complete as of range end</p>
          <AnalyticsChart title="Topic study time" category="Topic" data={activeSubject.topics.map(t => ({ day: t.name, hours: +(t.minutes/60).toFixed(2) }))}
            series={[series("hours","Study",colors.purple)]} unit="h"/>
          {activeSubject.topics.map(t => <p className="text-sm" key={t.id}>{t.name} · {fmt(t.minutes)} min · {t.status.replaceAll("_"," ")}</p>)}</> :
          <p className="text-muted">No subjects recorded.</p>}
      </section>
      <section className="ui-panel space-y-3"><div className="panel-heading"><h2 className="section-title">Strength progression</h2>
        {!!exercises.length && <select aria-label="Exercise" value={activeExercise ?? ""} onChange={e => setExercise(Number(e.target.value))}>
          {exercises.map(([id,name]) => <option key={id} value={id}>{name}</option>)}</select>}</div>
        <AnalyticsChart title="Maximum recorded load" description="Daily maximum external load per exercise." kind="line" unit="kg"
          data={(data.strength.filter(s => s.exercise_id === activeExercise)).map(s => ({ day: s.day, kg: s.kg }))}
          series={[series("kg","Load",colors.cyan)]}/>
      </section>
      <section className="ui-panel space-y-3"><h2 className="section-title">Goals and milestones</h2>
        <p className="text-sm text-muted">Current goal progress · {data.totals.goal_completions} goals and {data.totals.milestone_completions} milestones completed in range.</p>
        {data.goals.length ? data.goals.map(g => <div className="record-row" key={g.id}>
          <div className="flex justify-between gap-2"><strong>{g.objective}</strong><span>{g.percent}%</span></div>
          <progress className="progress-track mt-2" max={100} value={g.percent} aria-label={g.objective + " progress"}/>
          <p className="mt-1 text-sm text-muted">{g.completed_milestones} / {g.milestones} milestones · {g.status}</p></div>) :
          <p className="text-muted">No goals recorded.</p>}
      </section>
      <AnalyticsChart title="Goal and milestone completions"
        data={buckets.map(b => ({ day: b.day, goals: b.goal_completions, milestones: b.milestone_completions }))}
        series={[series("goals","Goals",colors.cyan), series("milestones","Milestones",colors.green)]}/>
      {!!data.postponements.length && <section className="ui-panel space-y-2"><h2 className="section-title">Postponement history</h2>
        {data.postponements.map((p,i) => <p className="text-sm" key={i}>{p.title} · {p.from && p.to ?
          p.from.replace("T"," ") + " → " + p.to.replace("T"," ") : "Deferred " + p.day}</p>)}</section>}
    </>}
    <section className="ui-panel space-y-3"><h2 className="section-title"><ClipboardCheck size={19}/> Weekly reports</h2>
      <p className="text-sm text-muted">Create a saved report for the week containing the end date. AI prioritizes verified findings and recommendations.</p>
      <label className="text-sm"><input type="checkbox" checked={ai} onChange={e => setAi(e.target.checked)}/> Use AI to rank suggestions</label>
      <button className="ui-button" disabled={busy || !data} onClick={createReport}>Create review for selected week</button>
      <div className="flex flex-wrap gap-2">{reviews.map(r => <button className="ui-button" key={r.id} onClick={() => selectReview(r)}>
        {r.week_start} · {r.state} · #{r.id}</button>)}</div>
      {selected && <div className="inset-panel space-y-3"><h3 className="font-semibold">Week of {selected.week_start} · {selected.state}</h3>
        <p className="text-sm text-muted">{selected.provider ? "AI ranked by " + selected.provider : "Rule-based report"}</p>
        {selected.metrics.report?.findings.map(f => <p className="text-sm" key={f.id}><strong>{f.kind}</strong> · {f.text}</p>)}
        {(selected.metrics.review_candidates ?? selected.suggestions).map(s => <div className="record-row" key={s.id}>
          <label><input type="checkbox" disabled={selected.state !== "draft"} checked={chosen.includes(s.id)}
            onChange={e => { setChosen(e.target.checked ? [...chosen, s.id] : chosen.filter(id => id !== s.id)); setConfirmed(false); }}/> {s.title}</label>
          <p className="text-sm text-muted">{s.evidence}</p><p className="text-sm">{s.action}</p></div>)}
        {selected.state === "draft" && <><button className="ui-button" disabled={busy || !changed || !chosen.length} onClick={saveReview}>Save selection</button>
          <label className="block text-sm"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/> Confirm decision on saved suggestions</label>
          <button className="ui-button" disabled={busy || !confirmed || changed || !chosen.length} onClick={() => decide("approve")}>Approve</button>{" "}
          <button className="ui-button" disabled={busy || !confirmed || changed} onClick={() => decide("reject")}>Reject</button></>}
      </div>}
    </section>
    <p className="text-xs text-muted">Dates use your local timezone. Missing records are not proof of inactivity. Chart buckets are clipped to the selected range.</p>
  </div>;
}
