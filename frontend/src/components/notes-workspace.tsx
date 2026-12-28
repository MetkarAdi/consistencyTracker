"use client";
import { useEffect, useState } from "react";
import { workspaceApi, openQuickAdd, workspaceChanged } from "@/lib/workspace-api";
import { Plus, Save } from "lucide-react";
type Note = { id: number; title: string; body: string };
export function NotesWorkspace() {
  const [notes, setNotes] = useState<Note[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [draft, setDraft] = useState({ title: "", body: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => workspaceApi<Note[]>("/notes?user_id=1").then(r => {
    setNotes(r);
    const id = Number(new URLSearchParams(location.search).get("id"));
    const first = r.find(n => n.id === id) || r[0];
    if (first) { setSelected(first.id); setDraft({ title: first.title, body: first.body }); }
  }).catch(e => setError(e.message));
  useEffect(() => { void load(); }, []);
  function choose(n: Note) { setSelected(n.id); setDraft({ title: n.title, body: n.body }); window.history.replaceState(null, "", "/notes?id=" + n.id); }
  async function save(e: React.FormEvent) {
    e.preventDefault(); if (!selected) return; setBusy(true); setError("");
    try { await workspaceApi("/notes/" + selected, "PUT", { user_id: 1, ...draft }); workspaceChanged();
      setNotes(old => old.map(n => n.id === selected ? { ...n, ...draft } : n)); }
    catch (e) { setError(e instanceof Error ? e.message : "Unable to save."); } finally { setBusy(false); }
  }
  return <div className="centre-page"><header className="page-heading"><p className="eyebrow mb-2">Workspace</p><h1 className="display-title">Notes</h1>
    <button className="ui-button mt-3" onClick={() => openQuickAdd("note")}><Plus size={16}/>Add note</button></header>
    {error && <p role="alert" className="text-danger">{error}</p>}
    <div className="dashboard-grid"><section className="ui-panel centre-list">{notes.length ? notes.map(n =>
      <button className={"centre-result " + (selected === n.id ? "selected" : "")} key={n.id} onClick={() => choose(n)}><strong>{n.title}</strong></button>)
      : <p className="text-muted">No notes yet.</p>}</section>
      {selected && <form className="ui-panel space-y-3" onSubmit={save}><label className="centre-field"><span>Title</span>
        <input required maxLength={255} value={draft.title} onChange={e => setDraft({ ...draft, title: e.target.value })}/></label>
        <label className="centre-field"><span>Note</span><textarea rows={12} maxLength={20000} value={draft.body} onChange={e => setDraft({ ...draft, body: e.target.value })}/></label>
        <button className="ui-button primary-action" disabled={busy}><Save size={16}/>Save changes</button></form>}</div></div>;
}
