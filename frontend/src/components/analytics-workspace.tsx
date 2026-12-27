"use client";
import { useEffect, useState } from "react";
import { analyticsApi, localDate, percent, query, useWorkspace } from "@/lib/analytics-api";
import { EmptyState } from "@/components/ui/structure";

type Metrics = {
  start: string; end_exclusive: string;
  office: { activity_minutes: number; activity_logs: number; learning_minutes: number };
  study: { minutes: number; topics_touched: number; topics_completed: number; total_topics: number;
    practice_sessions: number; practice_records: number; revision_minutes: number };
  fitness: { attended_sessions: number; recorded_workouts: number; missed_sessions: number; sets: number;
    reps: number; volume_kg: number; sets_without_load: number;
    progression: { exercise_id: number; first_max_kg: number; last_max_kg: number; change_kg: number }[] };
  schedule: { planned: number; completed: number; missed: number; pending: number; completion_rate: number | null };
  consistency: { active_days: number; elapsed_days: number; rate: number | null };
  review_candidates?: Suggestion[];
  comparison?: { previous_start: string; study_minutes_change: number; office_minutes_change: number; attended_sessions_change: number };
};
type Suggestion = { id: string; title: string; evidence: string; action: string };
type Review = { id: number; week_start: string; state: string; metrics: Metrics;
  suggestions: Suggestion[]; provider: string | null };
type Point = { start: string; study_minutes: number; office_minutes: number; volume_kg: number;
  completed: number; missed: number; consistency: number | null };
const panel = "ui-panel";
const button = "ui-button";
const field = "ui-field";

function TrendChart({ points, metric, max }: { points: Point[]; metric: "study_minutes" | "office_minutes" | "volume_kg" | "completed"; max: number }) {
  if (!points.length) return <EmptyState title="No trend data" detail="Activity logs will populate this chart."/>;
  return <div className="trend-chart">
    <div className="trend-grid" aria-hidden>{[0, .25, .5, .75, 1].map(v => <span key={v}>{Math.round(max * (1-v))}</span>)}</div>
    <div className="trend-bars" role="img" aria-label={points.map(p => p.start + ": " + p[metric]).join("; ")}>
      {points.map((p, i) => <div className="trend-column" key={p.start} title={p.start + ": " + p[metric]}>
        <div className="trend-bar" style={{ height: Math.max(p[metric] ? 2 : 0, p[metric] / max * 100) + "%" }}/>
        <span>{points.length <= 10 || i % 5 === 0 ? p.start.slice(5) : ""}</span>
      </div>)}
    </div>
  </div>;
}

export function AnalyticsWorkspace() {
  const { user, zone } = useWorkspace();
  const [period, setPeriod] = useState<"week" | "month">("week");
  const [anchor, setAnchor] = useState(localDate);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [trend, setTrend] = useState<Point[]>([]);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [recommendations, setRecommendations] = useState<{ id: number; content: string }[]>([]);
  const [selected, setSelected] = useState<Review | null>(null);
  const [chosen, setChosen] = useState<string[]>([]);
  const [confirmed, setConfirmed] = useState(false);
  const [ai, setAi] = useState(true);
  const [chart, setChart] = useState<"study_minutes" | "office_minutes" | "volume_kg" | "completed">("study_minutes");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function load() {
    if (!Number(user) || !anchor) return;
    const q = query(user, zone) + "&anchor=" + anchor + "&period=" + period;
    const [m, t, r, rec] = await Promise.all([analyticsApi("/metrics?" + q), analyticsApi("/trend?" + q),
      analyticsApi("/reviews?user_id=" + encodeURIComponent(user)),
      analyticsApi("/recommendations?user_id=" + encodeURIComponent(user))]);
    setMetrics(m); setTrend(t); setReviews(r); setRecommendations(rec);
  }
  useEffect(() => {
    setMetrics(null); setTrend([]); setSelected(null); setError("");
    void load().catch(e => setError(String(e)));
    // Refresh when the selected reporting scope changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user, zone, period, anchor]);
  function select(r: Review) { setSelected(r); setChosen(r.suggestions.map(s => s.id)); setConfirmed(false); }
  async function action(fn: () => Promise<void>) {
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(String(e)); } finally { setBusy(false); }
  }
  function create() {
    void action(async () => {
      const r = await analyticsApi("/reviews", { user_id: Number(user), week: anchor, timezone: zone, use_ai: ai }) as Review;
      setReviews(old => [r, ...old]); select(r);
    });
  }
  function save() {
    if (!selected) return;
    void action(async () => {
      const r = await analyticsApi("/reviews/" + selected.id + "/edit", { user_id: Number(user), suggestion_ids: chosen }) as Review;
      setReviews(old => old.map(x => x.id === r.id ? r : x)); select(r);
    });
  }
  function decide(decision: "approve" | "reject") {
    if (!selected || !confirmed) return;
    void action(async () => {
      const r = await analyticsApi("/reviews/" + selected.id + "/" + decision, { user_id: Number(user), confirmed: true }) as Review;
      setReviews(old => old.map(x => x.id === r.id ? r : x)); select(r);
    });
  }
  const changed = !!selected && JSON.stringify(chosen) !== JSON.stringify(selected.suggestions.map(s => s.id));
  const max = Math.max(1, ...trend.map(p => p[chart]));
  const cards = metrics ? [
    ["Office activity", metrics.office.activity_minutes + " min", metrics.office.learning_minutes + " min learning"],
    ["Study time", (metrics.study.minutes / 60).toFixed(1) + " h", metrics.study.revision_minutes + " min revision"],
    ["Topic coverage", metrics.study.topics_touched + " / " + metrics.study.total_topics, metrics.study.topics_completed + " completed"],
    ["Practice", metrics.study.practice_sessions + " sessions", metrics.study.practice_records + " practice records"],
    ["Gym attendance", metrics.fitness.attended_sessions + " attended", metrics.fitness.missed_sessions + " absent · " + metrics.fitness.recorded_workouts + " legacy workouts"],
    ["Workout volume", metrics.fitness.volume_kg + " kg", metrics.fitness.sets + " sets · " + metrics.fitness.reps + " reps"],
    ["Planned / completed", metrics.schedule.planned + " / " + metrics.schedule.completed,
      metrics.schedule.missed + " missed · " + metrics.schedule.pending + " pending"],
    ["Consistency", percent(metrics.consistency.rate), metrics.consistency.active_days + " / " + metrics.consistency.elapsed_days + " elapsed days"]
  ] : [];
  return <>
    <header className="page-heading"><p className="eyebrow mb-2">Workspace</p>
      <h1 className="display-title">Analytics</h1>
      <p className="mb-4 mt-2 text-muted">Activity patterns and progress over time.</p>
      <div className="flex flex-wrap items-center gap-3">
        <select className={field} value={period} onChange={e => setPeriod(e.target.value as "week" | "month")}>
          <option value="week">Weekly</option><option value="month">Monthly</option></select>
        <input className={field} type="date" value={anchor} onChange={e => setAnchor(e.target.value)}/></div>
    </header>
    {error && <p role="alert" className="mb-4 text-danger">{error}</p>}
    {metrics && <>
      <p className="mb-3 text-sm text-muted">{metrics.start} to {metrics.end_exclusive} (end exclusive)</p>
      <div className="analytics-metrics">{cards.map(([label, value, detail]) =>
        <section key={label}><p className="eyebrow">{label}</p>
          <p className="metric-value mt-2">{value}</p><p className="mt-1 text-xs text-muted">{detail}</p></section>)}</div>
      <section className={panel + " mt-5"}>
        <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-lg font-semibold">Period trends</h2>
          <select className={field} value={chart} onChange={e => setChart(e.target.value as typeof chart)}>
            <option value="study_minutes">Study minutes</option><option value="office_minutes">Office minutes</option>
            <option value="volume_kg">Workout volume (kg)</option><option value="completed">Completed blocks</option></select></div>
        <TrendChart points={trend} metric={chart} max={max}/>
        <details className="mt-3 text-sm text-muted"><summary>View data values</summary>
          <dl>{trend.map(p => <div key={p.start} className="flex justify-between border-b py-1"><dt>{p.start}</dt><dd>{p[chart]}</dd></div>)}</dl>
        </details>
      </section>
      <section className={panel + " mt-5"}><h2 className="font-semibold">Load progression</h2>
        {metrics.fitness.progression.length ? metrics.fitness.progression.map(p => <p key={p.exercise_id} className="mt-2 text-sm">
          Exercise #{p.exercise_id} · {p.first_max_kg} → {p.last_max_kg} kg ({p.change_kg >= 0 ? "+" : ""}{p.change_kg} kg)</p>) :
          <p className="mt-2 text-sm text-muted">At least two recorded load days per exercise are needed.</p>}
        <p className="mt-2 text-xs text-muted">{metrics.fitness.sets_without_load} sets have no recorded external load.</p>
      </section>
    </>}
    <section className={panel + " mt-5 space-y-3"}>
      <h2 className="text-xl font-semibold">Weekly reviews</h2>
      <p className="text-sm text-muted">Reviews use a saved snapshot of calculated statistics. Approval records suggestions for later planning.</p>
      <label className="text-sm"><input type="checkbox" checked={ai} onChange={e => setAi(e.target.checked)}/> Use AI to rank suggestions</label>{" "}
      <button className={button} disabled={busy || !metrics} onClick={create}>Create review for selected week</button>
      <div className="flex flex-wrap gap-2">{reviews.map(r => <button key={r.id} className={button} onClick={() => select(r)}>
        {r.week_start} · {r.state} · #{r.id}</button>)}</div>
      {selected && <div className="space-y-3 rounded-xl bg-elevated p-4">
        <h3 className="font-semibold">Week of {selected.week_start} · {selected.state}</h3>
        <p className="text-sm">Study {selected.metrics.study.minutes} min · Office {selected.metrics.office.activity_minutes} min ·
          {" "}{selected.metrics.fitness.attended_sessions} attended sessions · {selected.metrics.schedule.completed} completed blocks</p>
        {selected.metrics.comparison && <p className="text-sm text-muted">
          Study change vs comparable week: {selected.metrics.comparison.study_minutes_change} min ·
          {" "}Office change: {selected.metrics.comparison.office_minutes_change} min ·
          {" "}Attendance change: {selected.metrics.comparison.attended_sessions_change}
        </p>}
        <p className="text-xs text-muted">{selected.provider ? "Ranked by " + selected.provider : "Rule-based selection"}</p>
        {(selected.metrics.review_candidates ?? selected.suggestions).map(s => <div key={s.id} className="rounded-lg border bg-surface p-3">
          <label className="font-medium"><input type="checkbox" disabled={selected.state !== "draft"} checked={chosen.includes(s.id)}
            onChange={e => { setChosen(e.target.checked ? [...chosen, s.id] : chosen.filter(id => id !== s.id)); setConfirmed(false); }}/> {s.title}</label>
          <p className="mt-1 text-sm text-muted">{s.evidence}</p><p className="mt-1 text-sm">{s.action}</p></div>)}
        {selected.state === "draft" && <>
          <button className={button} disabled={busy || !changed || !chosen.length} onClick={save}>Save selection</button>
          <label className="block text-sm"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/> Confirm decision on saved suggestions</label>
          <button className={button} disabled={busy || !confirmed || changed || !chosen.length} onClick={() => decide("approve")}>Approve</button>{" "}
          <button className={button} disabled={busy || !confirmed || changed} onClick={() => decide("reject")}>Reject</button>
        </>}
      </div>}
    </section>
    {!!recommendations.length && <section className={panel + " mt-5 space-y-2"}>
      <h2 className="text-lg font-semibold">Unreviewed recommendations</h2>
      <p className="text-sm text-muted">These records have no linked feedback yet.</p>
      {recommendations.map(r => <p key={r.id} className="rounded border p-3 text-sm">#{r.id} · {r.content}</p>)}
    </section>}
  </>;
}
