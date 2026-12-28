"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Bell, Clock3, X, ArrowUpRight, RotateCcw } from "lucide-react";
import { workspaceApi, workspaceChanged } from "@/lib/workspace-api";
type Notice = { key: string; title: string; kind: string; actor: string; href: string; state: string;
  description?: string; recommendation?: string; snoozed_until?: string };
export function NotificationCentre() {
  const [items, setItems] = useState<Notice[]>([]);
  const [filter, setFilter] = useState("inbox");
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState("");
  const load = () => workspaceApi<Notice[]>("/notifications?user_id=1").then(r => { setItems(r); setLoaded(true); }).catch(e => setError(e.message));
  useEffect(() => { void load(); }, []);
  async function act(key: string, state: string) {
    setBusy(key); setError("");
    try { await workspaceApi("/notifications", "POST", { user_id: 1, key, state }); await load(); workspaceChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : "Action failed."); } finally { setBusy(""); }
  }
  const visible = items.filter(n => filter === "inbox" ? ["unread", "read"].includes(n.state) : n.state === filter);
  return <div className="centre-page"><header className="page-heading"><p className="eyebrow mb-2">Workspace</p>
    <h1 className="display-title">Notification centre</h1><p className="text-muted mt-2">Review patterns and requests from your workspace.</p></header>
    <nav className="centre-tabs" aria-label="Notification filters">{["inbox", "snoozed", "dismissed"].map(f =>
      <button key={f} className={filter === f ? "selected" : ""} onClick={() => setFilter(f)} aria-pressed={filter === f}>{f}</button>)}</nav>
    {error && <p role="alert" className="text-danger">{error}</p>}
    <section className="ui-panel centre-list">{!loaded && <p role="status">Loading notifications…</p>}
      {loaded && !visible.length && <p className="text-muted">No notifications here.</p>}
      {visible.map(n => <article className="centre-entry" key={n.key}>
        <div className="entry-meta"><span className="centre-chip"><Bell size={14}/>{n.kind}</span><span>{n.state}</span></div>
        <h3>{n.title}</h3>{n.description && <p>{n.description}</p>}{n.recommendation && <p className="text-muted">{n.recommendation}</p>}
        {n.snoozed_until && <p className="text-muted">Snoozed until {new Date(n.snoozed_until).toLocaleString()}</p>}
        <div className="centre-actions"><Link href={n.href} className="ui-button" onClick={() => { if (n.state === "unread") void act(n.key, "read"); }}>
          Review <ArrowUpRight size={15}/></Link>
          {filter === "inbox" ? <>
            <button className="ui-button" disabled={busy === n.key} onClick={() => void act(n.key, "snoozed")}><Clock3 size={15}/>Snooze 24h</button>
            <button className="ui-button" disabled={busy === n.key} onClick={() => void act(n.key, "dismissed")}><X size={15}/>Dismiss</button>
          </> : <button className="ui-button" disabled={busy === n.key} onClick={() => void act(n.key, "unread")}><RotateCcw size={15}/>Restore</button>}
        </div></article>)}
    </section></div>;
}
