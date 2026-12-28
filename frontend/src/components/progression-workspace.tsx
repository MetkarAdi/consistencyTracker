"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Award, BookOpen, Dumbbell, BriefcaseBusiness, Target, Trophy, TrendingUp, Sparkles, ArrowRight } from "lucide-react";
import { WORKSPACE_USER_ID } from "@/lib/analytics-api";
import { runWork } from "@/lib/work-queue";

type Area = "academic" | "fitness" | "office";
type Streak = { current: number; best: number; recovering: boolean; recovery_available: boolean };
type Track = { level: number; xp: number; level_xp: number; level_target: number; streak: Streak };
type Challenge = { area: Area; title: string; description: string; target: number; accepted: boolean; progress: number; complete: boolean };
type Summary = { enabled: boolean; overall?: Track; areas?: Record<Area, Track>;
  achievements?: { name: string; unlocked: boolean; threshold: number | null }[];
  milestones?: { xp: number; reached: boolean }[];
  bests?: { area: Area; label: string; value: number; unit?: string; day: string }[];
  recent?: { area: string; day: string; xp: number; explanation: string }[];
  weekly?: { week: string; provider: string; challenges: Challenge[] } | null };
type Settings = { enabled: boolean; timezone: string | null; timezone_locked: boolean };
const user_id = Number(WORKSPACE_USER_ID);
const areas: Area[] = ["academic", "fitness", "office"];
const info = { academic: { label: "Academic", icon: BookOpen }, fitness: { label: "Fitness", icon: Dumbbell },
  office: { label: "Professional", icon: BriefcaseBusiness } };
async function api(path: string, method = "GET", body?: object) {
  const r = await fetch("/api/backend/progression" + path, { method, cache: "no-store",
    headers: body ? { "Content-Type": "application/json" } : undefined, body: body ? JSON.stringify(body) : undefined });
  const data = await r.json();
  if (!r.ok) throw Error(typeof data.detail === "string" ? data.detail : "Check your progression settings.");
  return data;
}
async function loadProgress(): Promise<Summary> { return api("/refresh", "POST", { user_id }); }

export function ProgressionSummary({ detailed = false }: { detailed?: boolean }) {
  const [data, setData] = useState<Summary | null>(null);
  useEffect(() => { let live = true; void api("/settings?user_id=" + user_id).then(s =>
    s.enabled ? loadProgress() : null).then(d => { if (live) setData(d); }).catch(() => {});
    return () => { live = false; }; }, []);
  if (!data?.enabled || !data.overall || !data.areas) return null;
  const o = data.overall;
  return <section className="ui-panel mt-5 space-y-3">
    <div className="panel-heading"><h2 className="section-title"><TrendingUp size={19}/> Progression</h2>
      <Link className="ui-button" href="/progression">Details <ArrowRight size={15}/></Link></div>
    <div className="flex flex-wrap items-center justify-between gap-2"><strong>Level {o.level} · {o.xp} XP</strong>
      <span className="text-sm text-muted">{o.streak.current} active-day streak</span></div>
    <progress className="progress-track" value={o.level_xp} max={o.level_target} aria-label="Overall level progress"/>
    {detailed && <div className="progression-grid">{areas.map(a => <div key={a} className="inset-panel">
      <p className="text-sm text-muted">{info[a].label}</p><p className="font-semibold">Level {data.areas![a].level} · {data.areas![a].xp} XP</p>
    </div>)}</div>}
  </section>;
}

function TrackCard({ title, track, Icon }: { title: string; track: Track; Icon: typeof Award }) {
  return <article className="ui-panel space-y-3"><h3 className="section-title"><Icon size={19}/> {title}</h3>
    <p className="metric-value">Level {track.level}</p><p className="text-sm text-muted">{track.xp} XP total</p>
    <progress className="progress-track" value={track.level_xp} max={track.level_target} aria-label={title + " level progress"}/>
    <p className="text-sm text-muted">{track.level_xp} / {track.level_target} XP to next level</p>
    <p className="text-sm">{track.streak.current} active days · Best {track.streak.best}
      {track.streak.recovering && " · Recovery day"}</p>
  </article>;
}

export function ProgressionWorkspace() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [enabled, setEnabled] = useState(false);
  const [zone, setZone] = useState("UTC");
  const [data, setData] = useState<Summary | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    const s = await api("/settings?user_id=" + user_id) as Settings;
    setSettings(s); setEnabled(s.enabled);
    setZone(s.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC");
    setData(s.enabled ? await loadProgress() : null);
  }, []);
  useEffect(() => { void load().catch(e => setError(String(e))); }, [load]);
  async function run(fn: () => Promise<void>) {
    setBusy(true); setError(""); try { await fn(); } catch (e) { setError(String(e)); } finally { setBusy(false); }
  }
  return <div className="context-workspace space-y-5">
    <header className="page-heading workspace-heading"><div className="workspace-heading-main">
      <span className="workspace-symbol"><TrendingUp size={25}/></span><div><p className="eyebrow">Workspace</p>
      <h1 className="display-title">Progression</h1><p className="mt-2 text-muted">Optional recognition for completed work.</p></div>
    </div></header>
    {error && <p role="alert" className="chat-error">{error}</p>}
    <section className="ui-panel space-y-3 form-stack"><h2 className="section-title">Progression settings</h2>
      <label><input type="checkbox" checked={enabled} disabled={!settings || busy}
        onChange={e => setEnabled(e.target.checked)}/> Enable progression</label>
      <label>Timezone<input value={zone} disabled={!settings || busy || settings.timezone_locked} onChange={e => setZone(e.target.value)}/></label>
      <p className="text-sm text-muted">XP starts on the day you opt in. Pausing preserves earned progress. One missed day can be recovered within a rolling seven-day window.</p>
      <button className="ui-button primary-action" disabled={busy || !settings} onClick={() => void run(async () => {
        await api("/settings", "PUT", { user_id, enabled, timezone: zone }); await load();
      })}>Save settings</button>
    </section>
    {data?.enabled && data.overall && data.areas && <>
      <section className="space-y-3"><h2 className="section-title"><Target size={19}/> Overall</h2>
        <TrackCard title="Overall progression" track={data.overall} Icon={TrendingUp}/></section>
      <section className="space-y-3"><h2 className="section-title">Area progression</h2>
        <div className="progression-grid">{areas.map(a => <TrackCard key={a} title={info[a].label} track={data.areas![a]} Icon={info[a].icon}/>)}</div></section>
      <section className="ui-panel space-y-3"><div className="panel-heading"><h2 className="section-title"><Sparkles size={19}/> Weekly challenges</h2>
        {!data.weekly && <button className="ui-button" disabled={busy} onClick={() => void run(async () => {
          await runWork("progression.challenges", user_id, {}); await load();
        })}>Generate challenges</button>}</div>
        {!data.weekly && <p className="text-sm text-muted">Generate optional targets using your recorded activity. Accept each challenge separately.</p>}
        {data.weekly && <><p className="text-sm text-muted">Week of {data.weekly.week} · {data.weekly.provider}</p>
          {data.weekly.challenges.map(c => <article className="record-row space-y-2" key={c.area}>
            <h3 className="font-semibold">{c.title} · {info[c.area].label}</h3><p className="text-sm">{c.description}</p>
            <p className="text-sm text-muted">Target {c.target} {c.area === "fitness" ? "training days" : "minutes"} · 20 XP on completion</p>
            {c.accepted ? <><progress className="progress-track" max={c.target} value={Math.min(c.progress, c.target)} aria-label={c.title + " progress"}/>
              <p className="text-sm">{c.complete ? "Completed" : c.progress + " / " + c.target}</p></> :
              <button className="ui-button" disabled={busy} onClick={() => void run(async () => {
                await api("/challenges/accept", "POST", { user_id, area: c.area, confirmed: true }); await load();
              })}>Accept challenge</button>}
          </article>)}</>}
      </section>
      <section className="ui-panel space-y-3"><h2 className="section-title"><Award size={19}/> Achievements & milestones</h2>
        {data.achievements?.map(a => <p key={a.name} className="text-sm"><Trophy size={15} className="inline"/> {a.name} · {a.unlocked ? "Unlocked" : "Locked"}</p>)}
        <p className="text-sm text-muted">XP milestones</p><div className="flex flex-wrap gap-2">{data.milestones?.map(m =>
          <span className="intent-summary" key={m.xp}>{m.xp} XP · {m.reached ? "Reached" : "Upcoming"}</span>)}</div>
      </section>
      <section className="ui-panel space-y-2"><h2 className="section-title">Personal bests</h2>
        {data.bests?.length ? data.bests.map((b,i) => <p key={i} className="text-sm">{info[b.area].label} · {b.label} · {b.value} {b.unit || ""} · {b.day}</p>) :
          <p className="text-sm text-muted">Recorded activity will populate personal bests.</p>}</section>
      <section className="ui-panel space-y-2"><h2 className="section-title">Recent XP</h2>
        {data.recent?.length ? data.recent.map((r,i) => <p className="text-sm" key={i}>{r.day} · +{r.xp} XP · {r.explanation}</p>) :
          <p className="text-sm text-muted">Complete meaningful activities to earn XP.</p>}</section>
    </>}
    <p className="text-sm text-muted">Study and professional learning earn XP from 20 recorded minutes per day. Training days, completed office tasks and approved goal milestones also count. Corrections can adjust XP.</p>
  </div>;
}
