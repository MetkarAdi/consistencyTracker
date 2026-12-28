"use client";
import { apiFetch, ApiError } from "@/lib/api-client";
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowRight, ArrowUp, BookOpen, CalendarDays, Check, ChevronDown, ClipboardList, Dumbbell, FileText, History, MessageSquare, Paperclip, Plus, RotateCcw, Sparkles, SquarePen, X, Brain, Target } from "lucide-react";
import { WORKSPACE_USER_ID } from "@/lib/analytics-api";
import { runWork, uploadForWork, waitWork } from "@/lib/work-queue";

type Json = null | string | number | boolean | Json[] | { [key: string]: Json };
type Payload = { [key: string]: Json };
type Action = { id: number; kind: "task" | "record" | "academic" | "fitness" | "schedule" | "fact" | "goal"; title: string;
  payload: Payload; state: string; result: Record<string, unknown> | null };
type Field = { label: string; value: string };
type Message = { id: number; role: string; content: string; details: { intent?: string; modules?: string[];
  fields?: Field[]; questions?: string[]; orchestration?: {
    agents: { agent: string; status: string; tools: string[]; summary?: string }[]; supervisor: string; conflicts?: string[]
  } }; actions: Action[] };
type Attachment = { id: number; filename: string; message_id: number | null };
type Conversation = { id: number; title: string; messages: Message[]; attachments: Attachment[] };
type Thread = { id: number; title: string; updated_at: string };
type ReferenceMap = Record<string, { id: number; name?: string; title?: string }[]>;

const user = Number(WORKSPACE_USER_ID);
const prompts = [
  { icon: ClipboardList, title: "Organize my tasks", text: "Help me organize my tasks for this week.", tone: "office" },
  { icon: BookOpen, title: "Plan my study", text: "Help me create a study plan for my upcoming exams.", tone: "university" },
  { icon: Dumbbell, title: "Plan my workouts", text: "Help me plan my workouts for next week.", tone: "fitness" },
  { icon: CalendarDays, title: "Build my schedule", text: "Help me schedule my tasks, study and workouts this week.", tone: "planner" }
];
const kindIcons = { task: ClipboardList, record: FileText, academic: BookOpen, fitness: Dumbbell, schedule: CalendarDays, fact: Brain, goal: Target };
const label = (key: string) => key.replaceAll("_", " ").replace(/\b\w/g, c => c.toUpperCase());
const zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
async function request(path: string, method = "GET", body?: object | FormData) {
  const form = body instanceof FormData;
  return apiFetch("/api/backend/conversations" + path, { method, cache: "no-store",
    headers: body && !form ? { "Content-Type": "application/json" } : undefined,
    body: body ? form ? body : JSON.stringify(body) : undefined });
}

function ValueEditor({ value, onChange, name, disabled, references }: { value: Json; onChange: (v: Json) => void;
  name: string; disabled: boolean; references: ReferenceMap }) {
  if (Array.isArray(value)) return <fieldset className="json-group" disabled={disabled}>
    <legend>{label(name)}</legend>
    {value.map((item, i) => <div className="json-item" key={i}>
      <ValueEditor name={name === "allowed_exercise_ids" ? "exercise_id" : "Item " + (i + 1)} value={item} disabled={disabled} references={references}
        onChange={v => onChange(value.map((x, j) => i === j ? v : x))}/>
      <button className="icon-button" type="button" aria-label={"Remove item " + (i + 1)}
        onClick={() => onChange(value.filter((_, j) => i !== j))}><X size={16}/></button>
    </div>)}
    <button className="ui-button compact-button" type="button" onClick={() =>
      onChange([...value, value.length ? structuredClone(value[value.length - 1]) : ""])}><Plus size={14}/> Add item</button>
  </fieldset>;
  if (value !== null && typeof value === "object") return <fieldset className="json-group" disabled={disabled}>
    <legend>{label(name)}</legend>
    <div className="json-fields">{Object.entries(value).map(([key, item]) =>
      <ValueEditor key={key} name={key} value={item} disabled={disabled} references={references}
        onChange={v => onChange({ ...value, [key]: v })}/>)}</div>
  </fieldset>;
  if (typeof value === "boolean") return <label className="json-field"><input type="checkbox" checked={value}
    disabled={disabled} onChange={e => onChange(e.target.checked)}/> {label(name)}</label>;
  const resource = ({ topic_id: "topics", exercise_id: "exercises", project_id: "office_projects" } as Record<string,string>)[name];
  if (resource && references[resource]) return <label className="json-field">{label(name)}
    <select value={value ?? ""} disabled={disabled} onChange={e => onChange(e.target.value ? Number(e.target.value) : null)}>
      <option value="">Select record</option>
      {references[resource].map(r => <option key={r.id} value={r.id}>{r.name ?? r.title ?? "#" + r.id}</option>)}
    </select>
  </label>;
  const numeric = typeof value === "number";
  return <label className="json-field">{label(name)}
    <input value={value ?? ""} disabled={disabled} type={numeric ? "number" : "text"}
      onChange={e => onChange(numeric ? e.target.value === "" ? null : Number(e.target.value) : e.target.value)}/>
  </label>;
}

function ProposalCard({ action, threadId, onUpdate, references, onContinue }: { action: Action; threadId: number;
  onUpdate: (a: Action) => void; references: ReferenceMap; onContinue: (s: string) => void }) {
  const [payload, setPayload] = useState<Payload>(action.payload);
  const [advanced, setAdvanced] = useState(JSON.stringify(action.payload, null, 2));
  const [advancedDirty, setAdvancedDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [reviewedExercises, setReviewedExercises] = useState(false);
  const [reviewedFact, setReviewedFact] = useState(false);
  const [previewed, setPreviewed] = useState(action.result !== null && action.state === "pending");
  const Icon = kindIcons[action.kind];
  const pending = action.state === "pending";
  const taskUpdate = action.kind === "task" && payload.task_id != null;
  const factValues = payload.values && typeof payload.values === "object" && !Array.isArray(payload.values) ? payload.values : null;
  const needsFactReview = action.kind === "fact" && payload.operation !== "archive" && factValues?.certainty === "confirmed";
  function change(v: Payload) { setPayload(v); setAdvanced(JSON.stringify(v, null, 2)); setAdvancedDirty(false);
    setPreviewed(false); setConfirmed(false); setReviewedExercises(false); setReviewedFact(false); }
  async function run(decision: "preview" | "approve" | "reject") {
    setBusy(true); setError("");
    try {
      const base = "/" + threadId + "/actions/" + action.id + "/";
      const result = await request(base + decision, "POST", decision === "preview" ?
        { user_id: user, payload } : { user_id: user, confirmed: true, reviewed_exercises: reviewedExercises, reviewed_fact: reviewedFact }) as Action;
      setPayload(result.payload); setAdvanced(JSON.stringify(result.payload, null, 2));
      setPreviewed(decision === "preview"); setConfirmed(false); onUpdate(result);
    } catch (e) { setError(String(e)); } finally { setBusy(false); }
  }
  const blocks = action.kind === "schedule" && previewed && Array.isArray(action.result?.blocks)
    ? action.result.blocks as { title: string; start: string; end: string }[] : [];
  return <section className="proposal-card">
    <div className="proposal-heading"><span className="panel-icon"><Icon size={17}/></span>
      <div><p className="eyebrow">{label(action.kind)} proposal</p><h3>{action.title}</h3></div>
      <span className="proposal-status">{pending ? "Needs review" : label(action.state)}</span></div>
    {pending && <>
      <p className="text-sm text-muted">Review and edit the details before approving.</p>
      <details className="proposal-details" open><summary>Editable details</summary>
        <ValueEditor name="Proposal" value={payload} disabled={busy} references={references} onChange={v => change(v as Payload)}/>
      </details>
      <details className="proposal-details"><summary>Advanced JSON</summary>
        <textarea aria-label="Proposal JSON" className="w-full font-mono text-sm" rows={8} value={advanced}
          onChange={e => { setAdvanced(e.target.value); setAdvancedDirty(true); setPreviewed(false); setConfirmed(false); }}/>
        <button className="ui-button mt-2" onClick={() => { try { const v = JSON.parse(advanced);
          if (!v || typeof v !== "object" || Array.isArray(v)) throw Error("Expected an object");
          change(v); setError(""); } catch { setError("Enter a valid JSON object."); } }}>Apply JSON</button>
      </details>
      {action.kind === "schedule" && previewed && <div className="schedule-preview"><h4>Scheduled blocks</h4>
        {!blocks.length && <p>No blocks scheduled.</p>}
        {blocks.map((b, i) => <p key={i}>{b.start.slice(0, 16).replace("T", " ")} – {b.end.slice(11,16)} · {b.title}</p>)}
        {Array.isArray(action.result?.unplanned) && action.result.unplanned.length > 0 &&
          <p>Unplanned: {(action.result.unplanned as string[]).join(", ")}</p>}</div>}
      <div className="proposal-controls">
        <button className="ui-button" disabled={busy || advancedDirty} onClick={() => void run("preview")}>Validate & preview</button>
        {previewed && <label><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/>
          Confirm {action.kind === "task" ? taskUpdate ? "update" : "creation" : action.kind === "record" ? "creation" : action.kind === "fact" || action.kind === "goal" ? "change" : "activation"}</label>}
        {previewed && needsFactReview && <label><input type="checkbox" checked={reviewedFact}
          onChange={e => setReviewedFact(e.target.checked)}/> I confirm this as a fact</label>}
        {previewed && action.kind === "fitness" && <label><input type="checkbox" checked={reviewedExercises}
          onChange={e => setReviewedExercises(e.target.checked)}/> I reviewed permitted exercises and restrictions</label>}
        <button className="ui-button primary-action" disabled={busy || !previewed || !confirmed || (action.kind === "fitness" && !reviewedExercises) || (needsFactReview && !reviewedFact)}
          onClick={() => void run("approve")}><Check size={16}/> {action.kind === "task" ? taskUpdate ? "Approve & update" : "Approve & create" : action.kind === "record" ? "Approve & create" : action.kind === "fact" || action.kind === "goal" ? "Approve change" : "Approve & activate"}</button>
        <button className="ui-button" disabled={busy} onClick={() => void run("reject")}>Reject</button>
      </div>
    </>}
    {action.state === "approved" && <p className="text-sm text-muted">Saved to your workspace · #{String(action.result?.saved_id ?? "")}</p>}
    {action.state === "approved" && action.kind === "record" &&
      <button className="ui-button mt-2" onClick={() => onContinue("Continue planning using the newly created " + action.title + ". ")}>
        Continue planning <ArrowRight size={15}/></button>}
    {error && <p role="alert" className="text-danger">{error}</p>}
  </section>;
}

function Understanding({ message, onFollowUp }: { message: Message; onFollowUp: (s: string) => void }) {
  const [fields, setFields] = useState<Field[]>(message.details.fields ?? []);
  const questions = message.details.questions ?? [];
  const modules = message.details.modules ?? [];
  const orchestration = message.details.orchestration;
  if (!fields.length && !questions.length && !modules.length && !message.details.intent && !orchestration) return null;
  return <div className="understanding">
    {(!!modules.length || !!message.details.intent) && <div className="intent-summary">
      {message.details.intent && <span>Intent · {message.details.intent}</span>}
      {modules.map(m => <span key={m}>{label(m)}</span>)}
    </div>}
    {orchestration && <details className="proposal-details">
      <summary>Agent coordination · {orchestration.agents.length} specialists</summary>
      {orchestration.agents.map(a => <div key={a.agent} className="agent-summary">
        <strong>{label(a.agent)} · {label(a.status)}</strong>
        {a.summary && <p>{a.summary}</p>}
        <p className="text-muted">Read tools: {a.tools.map(label).join(", ")}</p>
      </div>)}
      <p className="text-sm text-muted">Supervisor · {label(orchestration.supervisor)}</p>
      {orchestration.conflicts?.map((c, i) => <p key={i} className="text-sm text-muted">{c}</p>)}
    </details>}
    {!!fields.length && <details className="proposal-details"><summary>Extracted information</summary>
      {fields.map((f, i) => <label key={i} className="json-field">{f.label}
        <input value={f.value} onChange={e => setFields(old => old.map((x,j) => i === j ? { ...x, value: e.target.value } : x))}/></label>)}
      <button className="ui-button mt-2" onClick={() => onFollowUp("Update the details: " + fields.map(f => f.label + ": " + f.value).join("; "))}>
        Use edited details <ArrowRight size={15}/></button>
    </details>}
    {!!questions.length && <div className="followup-questions"><h4>To clarify</h4>
      {questions.map((q,i) => <button key={i} className="question-button" onClick={() => onFollowUp("Regarding “" + q + "”: ")}>{q} <ArrowRight size={15}/></button>)}
    </div>}
  </div>;
}

export function ConversationWorkspace() {
  const [threads, setThreads] = useState<Thread[]>([]);
  const [thread, setThread] = useState<Conversation | null>(null);
  const [draft, setDraft] = useState("");
  const [files, setFiles] = useState<Attachment[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [historyOpen, setHistoryOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const [references, setReferences] = useState<ReferenceMap>({});
  const input = useRef<HTMLTextAreaElement>(null);
  const upload = useRef<HTMLInputElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const sending = useRef(false);
  const pendingSubmission = useRef<{ fingerprint: string; id: string } | null>(null);
  const refreshList = useCallback(async () => { setThreads(await request("?user_id=" + user)); }, []);
  const load = useCallback(async (id: number | null) => {
    setError(""); setFailed(false); setFiles([]); setDraft(""); setHistoryOpen(false);
    if (id === null) { setThread(null); return; }
    try {
      try {
        const jobs = await apiFetch<{ id: string; state: string; operation: string }[]>(`/api/backend/jobs?user_id=${user}&target_id=${id}`, { cache: "no-store" });
        const active = jobs.find(j => ["conversation.send", "conversation.retry", "conversation.attach"].includes(j.operation) &&
          ["queued", "running"].includes(j.state));
        if (active) {
          setBusy(true);
          try { await waitWork(active.id, user); }
          finally { setBusy(false); }
        }
      } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
      const data = await request("/" + id + "?user_id=" + user) as Conversation;
      setThread(data); setFiles(data.attachments.filter(a => a.message_id === null));
      setFailed(data.messages.at(-1)?.role === "user");
    } catch (e) { setError(String(e)); setThread(null); }
  }, []);
  useEffect(() => {
    const read = () => { const id = Number(new URLSearchParams(location.search).get("conversation"));
      void load(id > 0 ? id : null); };
    read(); void refreshList().catch(e => setError(String(e)));
    window.addEventListener("popstate", read);
    return () => window.removeEventListener("popstate", read);
  }, [load, refreshList]);
  const refreshReferences = useCallback(async () => {
    const entries = await Promise.all(["topics", "exercises", "office_projects"].map(async resource => {
      return [resource, await apiFetch("/api/backend/records/" + resource + "?user_id=" + user, { cache: "no-store" })] as const;
    }));
    setReferences(Object.fromEntries(entries));
  }, []);
  useEffect(() => { void refreshReferences().catch(() => {}); }, [refreshReferences]);
  function navigate(id: number | null) {
    window.history.pushState(null, "", id ? "/?conversation=" + id : "/");
    void load(id);
  }
  async function ensureThread() {
    if (thread) return thread;
    const created = await request("", "POST", { user_id: user }) as Conversation;
    setThread(created); window.history.replaceState(null, "", "/?conversation=" + created.id);
    await refreshList(); return created;
  }
  async function send(retry = false) {
    if (sending.current || busy || (!retry && !draft.trim() && !files.length)) return;
    sending.current = true;
    setBusy(true); setError("");
    let current = thread;
    try {
      current = await ensureThread();
      const fingerprint = JSON.stringify([current.id, retry, draft.trim(), files.map(f => f.id)]);
      if (pendingSubmission.current?.fingerprint !== fingerprint) {
        pendingSubmission.current = { fingerprint, id: crypto.randomUUID() };
      }
      const result = await runWork<Conversation>(retry ? "conversation.retry" : "conversation.send", user, retry ?
        { user_id: user, timezone: zone() } : { user_id: user, timezone: zone(),
          text: draft.trim() || "Review the attached documents.", attachment_ids: files.map(f => f.id) },
          { targetId: current.id, id: pendingSubmission.current.id });
      pendingSubmission.current = null;
      setThread(result); setDraft(""); setFiles([]); setFailed(false);
      void refreshList().catch(() => {});
      setTimeout(() => bottom.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 50);
    } catch (e) {
      if (e instanceof ApiError && (e.kind === "job" || (e.status !== null && e.status >= 400 && e.status < 500))) pendingSubmission.current = null;
      setError(e instanceof Error ? e.message : String(e));
      if (current) {
        try {
          const updated = await request("/" + current.id + "?user_id=" + user) as Conversation;
          setThread(updated); setFailed(updated.messages.at(-1)?.role === "user");
          const submittedText = draft.trim() || "Review the attached documents.";
          const newMessages = updated.messages.slice(current.messages.length);
          if (!retry && newMessages.some(m => m.role === "user" && m.content === submittedText)) {
            pendingSubmission.current = null;
            setDraft(""); setFiles([]);
          }
        } catch {}
      }
    } finally { sending.current = false; setBusy(false); }
  }
  async function addFiles(selected: FileList | null) {
    if (!selected?.length) return;
    const list = Array.from(selected);
    if (list.length + files.length > 5) { setError("Attach up to five files per message."); return; }
    setBusy(true); setError("");
    try {
      const current = await ensureThread();
      for (const file of list) {
        const uploadId = await uploadForWork(file, user);
        const item = await runWork<Attachment>("conversation.attach", user, {}, { targetId: current.id, uploadId });
        setFiles(old => [...old, item]);
      }
    } catch (e) { setError(String(e)); } finally { setBusy(false); if (upload.current) upload.current.value = ""; }
  }
  async function removeFile(id: number) {
    if (!thread) return;
    try { await request("/" + thread.id + "/attachments/" + id + "?user_id=" + user, "DELETE");
      setFiles(old => old.filter(f => f.id !== id)); } catch (e) { setError(String(e)); }
  }
  function compose(text: string) { setDraft(text); input.current?.focus(); }
  function updateAction(action: Action) {
    setThread(old => old && ({ ...old, messages: old.messages.map(m => ({ ...m,
      actions: m.actions.map(a => a.id === action.id ? action : a) })) }));
    if (action.state === "approved" && action.kind === "record") void refreshReferences().catch(() => {});
  }
  const messages = thread?.messages ?? [];
  return <div className="conversation-layout">
    <aside className={"conversation-history" + (historyOpen ? " history-open" : "")}>
      <div className="history-heading"><span><History size={17}/> Conversations</span>
        <button className="icon-button" aria-label="New conversation" disabled={busy} onClick={() => navigate(null)}><SquarePen size={18}/></button></div>
      <button className="new-chat" disabled={busy} onClick={() => navigate(null)}><Plus size={17}/> New conversation</button>
      <div className="thread-list">{threads.length ? threads.map(t => <button key={t.id} disabled={busy}
        className={"thread-link" + (thread?.id === t.id ? " selected" : "")} onClick={() => navigate(t.id)}>
        <MessageSquare size={16}/><span>{t.title}</span></button>) : <p className="text-sm text-muted">Your conversations will appear here.</p>}</div>
      <Link href="/dashboard" className="quiet-link mt-4">Open dashboard <ArrowRight size={15}/></Link>
    </aside>
    <section className="chat-area" aria-label="Conversation workspace">
      <div className="chat-toolbar"><div className="section-title"><Sparkles size={18}/> Conversation</div>
        <button className="ui-button history-toggle" aria-expanded={historyOpen} onClick={() => setHistoryOpen(!historyOpen)}>
          <History size={16}/> History <ChevronDown size={14}/></button>
        {thread && <button className="ui-button" disabled={busy} onClick={() => navigate(null)}><Plus size={16}/> New</button>}
      </div>
      <div className="chat-stream" aria-live="polite">
        {!messages.length && <div className="chat-welcome">
          <span className="chat-emblem"><Sparkles size={27} strokeWidth={1.5}/></span>
          <p className="eyebrow">Consistency workspace</p>
          <h1>What would you like to work on?</h1>
          <p>Describe your goals in your own words. I’ll help turn them into plans you can review and approve.</p>
          <div className="prompt-grid">{prompts.map(({ icon: Icon, title, text, tone }) =>
            <button className={"prompt-card area-" + tone} key={title} onClick={() => compose(text)}>
              <span className="prompt-icon"><Icon size={19}/></span><span>{title}</span><ArrowRight size={16}/></button>)}</div>
        </div>}
        {messages.map(m => <article className={"chat-message " + (m.role === "user" ? "from-user" : "from-assistant")} key={m.id}>
          <span className="message-avatar">{m.role === "user" ? <MessageSquare size={17}/> : <Sparkles size={17}/>}</span>
          <div className="message-body"><p className="message-author">{m.role === "user" ? "You" : "Consistency OS"}</p>
            <p className="message-text">{m.content}</p>
            {thread?.attachments.filter(a => a.message_id === m.id).map(a => <span key={a.id} className="attachment-chip"><FileText size={14}/> {a.filename}</span>)}
            {m.role === "assistant" && <Understanding message={m} onFollowUp={compose}/>}
            {m.actions.map(a => <ProposalCard key={a.id} action={a} threadId={thread!.id} onUpdate={updateAction}
              references={references} onContinue={compose}/>)}
          </div>
        </article>)}
        {busy && <p className="chat-working" role="status">Working on your request…</p>}
        <div ref={bottom}/>
      </div>
      <div className="composer-wrap">
        {error && <p role="alert" className="chat-error">{error}</p>}
        {failed && <button className="ui-button mb-2" disabled={busy} onClick={() => void send(true)}><RotateCcw size={15}/> Retry response</button>}
        <div className="composer">
          {!!files.length && <div className="attachment-list">{files.map(f => <span key={f.id} className="attachment-chip">
            <FileText size={14}/> {f.filename}<button aria-label={"Remove " + f.filename} onClick={() => void removeFile(f.id)}><X size={14}/></button>
          </span>)}</div>}
          <textarea ref={input} rows={3} placeholder="Describe a goal, task, schedule or change…" value={draft} maxLength={12000}
            aria-label="Message Consistency OS" disabled={busy} onChange={e => setDraft(e.target.value)}
            onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault(); void send(); } }}/>
          <div className="composer-actions">
            <input ref={upload} type="file" tabIndex={-1} className="sr-only" multiple accept=".pdf,.docx,.txt,.png,.jpg,.jpeg,.webp,.tiff"
              onChange={e => void addFiles(e.target.files)}/>
            <button className="ui-button" disabled={busy} onClick={() => upload.current?.click()}><Paperclip size={17}/> Attach files</button>
            <button className="send-button" aria-label="Send message" disabled={busy || (!draft.trim() && !files.length)}
              onClick={() => void send()}><ArrowUp size={20}/></button>
          </div>
        </div>
        <p className="composer-note">Enter to send · Shift + Enter for a new line · PDF, DOCX, TXT and images</p>
      </div>
    </section>
  </div>;
}
