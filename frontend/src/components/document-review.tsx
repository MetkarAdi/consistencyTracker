"use client";
import { useState } from "react";

type Item = { label: string; marks: number | null; weightage: string | null };
type Exam = Item & { date: string | null };
type Unit = Item & { topics: Item[] };
type Subject = Item & { units: Unit[]; topics: Item[]; exams: Exam[] };
type Document = { subjects: Subject[] };
type Review = { filename: string; fingerprint: string; document: Document };
const empty = (): Item => ({ label: "", marks: null, weightage: null });

function Fields({ item, change, exam = false }: { item: Item | Exam; change: (v: Item | Exam) => void; exam?: boolean }) {
  const cls = "rounded border border-slate-300 bg-white px-2 py-1 text-sm";
  return <div className="flex flex-wrap gap-2">
    <input className={cls} aria-label="Original label" placeholder="Original label" value={item.label} onChange={e => change({ ...item, label: e.target.value })}/>
    <input className={cls} aria-label="Marks" type="number" min="0" placeholder="Marks" value={item.marks ?? ""} onChange={e => change({ ...item, marks: e.target.value === "" ? null : Number(e.target.value) })}/>
    <input className={cls} aria-label="Weightage" placeholder="Weightage" value={item.weightage ?? ""} onChange={e => change({ ...item, weightage: e.target.value || null })}/>
    {exam && <input className={cls} aria-label="Exam date" placeholder="Date as written / YYYY-MM-DD" value={(item as Exam).date ?? ""} onChange={e => change({ ...item, date: e.target.value || null })}/>}
  </div>;
}

export function DocumentReview() {
  const [file, setFile] = useState<File | null>(null);
  const [user, setUser] = useState("1");
  const [review, setReview] = useState<Review | null>(null);
  const [status, setStatus] = useState("");
  const [progress, setProgress] = useState(0);
  const [busy, setBusy] = useState(false);
  const [approved, setApproved] = useState(false);
  const [storeOriginal, setStoreOriginal] = useState(false);
  const button = "rounded border border-slate-300 px-3 py-1 text-sm";
  function upload() {
    if (!file) return;
    setBusy(true); setReview(null); setApproved(false); setProgress(0); setStatus("Uploading");
    const data = new FormData(); data.append("file", file); data.append("user_id", user);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/backend/documents/extract");
    xhr.upload.onprogress = e => { if (e.lengthComputable) setProgress(Math.round(e.loaded / e.total * 100)); };
    xhr.upload.onload = () => setStatus("Processing document and extracting with AI");
    xhr.onerror = () => { setStatus("Upload failed. Please retry."); setBusy(false); };
    xhr.onload = () => {
      setBusy(false);
      try {
        const result = JSON.parse(xhr.responseText);
        if (xhr.status < 200 || xhr.status >= 300) { setStatus(typeof result.detail === "string" ? result.detail : "Extraction failed."); return; }
        setReview(result); setStatus("Ready for review. Nothing has been added to academics.");
      } catch { setStatus("Unexpected response."); }
    };
    xhr.send(data);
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
      let response: Response;
      if (storeOriginal && file) {
        const data = new FormData();
        data.append("approval", JSON.stringify(approval)); data.append("file", file);
        response = await fetch("/api/backend/documents/approve-with-original", { method: "POST", body: data });
      } else {
        response = await fetch("/api/backend/documents/approve", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(approval)
        });
      }
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Validation failed.");
      setReview(null); setApproved(false);
      setStatus(["Approved extraction saved.", ...(result.warnings ?? [])].join(" "));
    } catch (e) { setStatus(String(e)); } finally { setBusy(false); }
  }
  return <section className="mt-8 space-y-4 rounded-xl border border-slate-200 bg-white p-5">
    <h2 className="text-xl font-semibold">Import academic document</h2>
    <p className="text-sm text-slate-600">PDF, scanned PDF, image, DOCX or TXT, up to 20 MiB. Review every extracted label before saving.</p>
    <div className="flex flex-wrap items-center gap-3">
      <label className="text-sm">Workspace user ID <input className="w-20 rounded border px-2 py-1" type="number" min="1" value={user} disabled={busy || !!review} onChange={e => setUser(e.target.value)}/></label>
      <input type="file" accept=".pdf,.docx,.txt,.png,.jpg,.jpeg,.webp,.tiff" disabled={busy} onChange={e => { setFile(e.target.files?.[0] ?? null); setReview(null); setStatus(""); }}/>
      <button className={button} disabled={!file || busy} onClick={upload}>Extract</button>
    </div>
    {busy && <progress className="w-full" max={100} value={progress}/>}
    <p role="status" className="text-sm text-slate-600">{status}</p>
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
        onChange={e => { setStoreOriginal(e.target.checked); setApproved(false); }}/> Keep the original file in the database on approval</label>
      <div><label className="text-sm"><input type="checkbox" checked={approved} onChange={e => setApproved(e.target.checked)}/> I approve this academic data</label></div>
      <button className={button} disabled={!approved || busy} onClick={save}>Save approved data</button>
    </div>}
  </section>;
}
