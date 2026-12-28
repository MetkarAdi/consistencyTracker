"use client";
import { WORKSPACE_USER_ID } from "@/lib/analytics-api";
import { useEffect, useState } from "react";
import { FileUp } from "lucide-react";
import { runWork, uploadForWork, waitWork } from "@/lib/work-queue";

type Item = { label: string; marks: number | null; weightage: string | null };
type Exam = Item & { date: string | null };
type Unit = Item & { topics: Item[] };
type Subject = Item & { units: Unit[]; topics: Item[]; exams: Exam[] };
type Document = { subjects: Subject[] };
type Review = { filename: string; fingerprint: string; document: Document };
const empty = (): Item => ({ label: "", marks: null, weightage: null });

function Fields({ item, change, exam = false }: { item: Item | Exam; change: (v: Item | Exam) => void; exam?: boolean }) {
  const cls = "rounded border border-line-strong bg-surface px-2 py-1 text-sm";
  return <div className="flex flex-wrap gap-2">
    <input className={cls} aria-label="Original label" placeholder="Original label" value={item.label} onChange={e => change({ ...item, label: e.target.value })}/>
    <input className={cls} aria-label="Marks" type="number" min="0" placeholder="Marks" value={item.marks ?? ""} onChange={e => change({ ...item, marks: e.target.value === "" ? null : Number(e.target.value) })}/>
    <input className={cls} aria-label="Weightage" placeholder="Weightage" value={item.weightage ?? ""} onChange={e => change({ ...item, weightage: e.target.value || null })}/>
    {exam && <input className={cls} aria-label="Exam date" placeholder="Date as written / YYYY-MM-DD" value={(item as Exam).date ?? ""} onChange={e => change({ ...item, date: e.target.value || null })}/>}
  </div>;
}

export function DocumentReview() {
  const [file, setFile] = useState<File | null>(null);
  const user = WORKSPACE_USER_ID;
  const [review, setReview] = useState<Review | null>(null);
  const [status, setStatus] = useState("");
  const [progress, setProgress] = useState(0);
  const [busy, setBusy] = useState(false);
  const [approved, setApproved] = useState(false);
  const [storeOriginal, setStoreOriginal] = useState(false);
  const [uploadId, setUploadId] = useState<string | null>(null);
  const recoveryKey = "consistency-document-review-" + user;
  useEffect(() => {
    let saved: { jobId: string; uploadId: string } | null = null;
    try { saved = JSON.parse(localStorage.getItem(recoveryKey) || "null"); } catch {}
    if (!saved) return;
    let live = true;
    setBusy(true); setStatus("Restoring document review");
    const id = saved.uploadId;
    void waitWork<Review>(saved.jobId, Number(user)).then(result => {
      if (live) { setUploadId(id); setReview(result); setStatus("Ready for review. Nothing has been added to academics."); }
    }).catch(e => {
      if (live) { setStatus(String(e)); localStorage.removeItem(recoveryKey); }
    }).finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
  }, [recoveryKey, user]);
  const button = "ui-button";
  async function upload() {
    if (!file) return;
    setBusy(true); setReview(null); setApproved(false); setProgress(0); setStatus("Uploading");
    try {
      const id = await uploadForWork(file, Number(user), setProgress);
      setUploadId(id); setStatus("Processing document and extracting with AI");
      const result = await runWork<Review>("documents.extract", Number(user), {}, { uploadId: id,
        onSubmitted: jobId => { try { localStorage.setItem(recoveryKey, JSON.stringify({ jobId, uploadId: id })); } catch {} } });
      setReview(result); setStatus("Ready for review. Nothing has been added to academics.");
    } catch (e) { setStatus(e instanceof Error ? e.message : "Extraction failed."); }
    finally { setBusy(false); }
  }
  function updateSubject(index: number, subject: Subject) {
    if (!review) return;
    const subjects = review.document.subjects.map((s, i) => i === index ? subject : s);
    setReview({ ...review, document: { subjects } }); setApproved(false);
  }
  async function save() {
    if (!review || !approved) return;
    setBusy(true); setStatus("Saving approved extraction");
    try {
      const approval = { ...review, user_id: Number(user), approved: true };
      let result: { detail?: string; warnings?: string[] };
      if (storeOriginal && uploadId) {
        result = await runWork("documents.approve_original", Number(user), approval, { uploadId });
      } else {
        const response = await fetch("/api/backend/documents/approve", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(approval)
        });
        result = await response.json();
        if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Validation failed.");
      }
      setReview(null); setApproved(false);
      try { localStorage.removeItem(recoveryKey); } catch {}
      setStatus(["Approved extraction saved.", ...(result.warnings ?? [])].join(" "));
    } catch (e) { setStatus(String(e)); } finally { setBusy(false); }
  }
  return <section id="document-import" className="ui-panel mt-6 space-y-4">
    <h2 className="section-title"><FileUp size={19}/> Import academic document</h2>
    <p className="text-sm text-muted">PDF, scanned PDF, image, DOCX or TXT, up to 20 MiB. Review every extracted label before saving.</p>
    <div className="flex flex-wrap items-center gap-3">
      <input type="file" accept=".pdf,.docx,.txt,.png,.jpg,.jpeg,.webp,.tiff" disabled={busy} onChange={e => {
        setFile(e.target.files?.[0] ?? null); setReview(null); setStatus(""); setUploadId(null);
        try { localStorage.removeItem(recoveryKey); } catch {}
      }}/>
      <button className={button + " primary-action"} disabled={!file || busy} onClick={upload}>Extract</button>
    </div>
    {busy && <progress className="w-full" max={100} value={progress}/>}
    <p role="status" className="text-sm text-muted">{status}</p>
    {review && <div className="space-y-4">
      <h3 className="font-semibold">Review {review.filename}</h3>
      {review.document.subjects.map((s, si) => <div key={si} className="space-y-3 rounded-lg border p-3">
        <Fields item={s} change={v => updateSubject(si, { ...s, ...v })}/>
        {(["topics", "units", "exams"] as const).map(kind => <div key={kind} className="space-y-2 pl-3">
          <h4 className="text-sm font-medium capitalize">{kind}</h4>
          {s[kind].map((item, i) => <div key={i} className="space-y-2">
            <Fields item={item} exam={kind === "exams"} change={v => {
              const next = [...s[kind]]; next[i] = { ...item, ...v } as never;
              updateSubject(si, { ...s, [kind]: next });
            }}/>
            {kind === "units" && <div className="space-y-2 pl-3">
              {(item as Unit).topics.map((t, ti) => <Fields key={ti} item={t} change={v => {
                const units = [...s.units]; const topics = [...units[i].topics]; topics[ti] = v;
                units[i] = { ...units[i], topics }; updateSubject(si, { ...s, units });
              }}/>)}
              <button className={button} onClick={() => { const units = [...s.units]; units[i] = { ...units[i], topics: [...units[i].topics, empty()] }; updateSubject(si, { ...s, units }); }}>Add unit topic</button>
            </div>}
            <button className={button} onClick={() => updateSubject(si, { ...s, [kind]: s[kind].filter((_, j) => j !== i) })}>Remove {kind.slice(0, -1)}</button>
          </div>)}
          <button className={button} onClick={() => {
            const item = kind === "units" ? { ...empty(), topics: [] } : kind === "exams" ? { ...empty(), date: null } : empty();
            updateSubject(si, { ...s, [kind]: [...s[kind], item] });
          }}>Add {kind === "topics" ? "topic" : kind.slice(0, -1)}</button>
        </div>)}
        <button className={button} onClick={() => { setReview({ ...review, document: { subjects: review.document.subjects.filter((_, i) => i !== si) } }); setApproved(false); }}>Remove subject</button>
      </div>)}
      <button className={button} onClick={() => { setReview({ ...review, document: { subjects: [...review.document.subjects, { ...empty(), units: [], topics: [], exams: [] }] } }); setApproved(false); }}>Add subject</button>
      <label className="block text-sm"><input type="checkbox" checked={storeOriginal}
        onChange={e => { setStoreOriginal(e.target.checked); setApproved(false); }}/> Keep the original file in configured storage on approval</label>
      <div><label className="text-sm"><input type="checkbox" checked={approved} onChange={e => setApproved(e.target.checked)}/> I approve this academic data</label></div>
      <button className={button + " primary-action"} disabled={!approved || busy} onClick={save}>Save approved data</button>
    </div>}
  </section>;
}
