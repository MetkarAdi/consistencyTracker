type Job<T> = { id: string; state: "queued" | "running" | "succeeded" | "failed" | "interrupted";
  result: T | null; error: string | null };
export type Operation = "conversation.send" | "conversation.retry" | "conversation.attach" |
  "documents.extract" | "documents.approve_original" | "planning.generate" | "analytics.report" | "progression.challenges";
const base = "/api/backend/jobs";
const sleep = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));
async function json<T>(response: Response): Promise<T> {
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Background request failed.");
  return data as T;
}
function post(body: object) {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}
export async function uploadForWork(file: File, userId: number, onProgress?: (percent: number) => void): Promise<string> {
  const upload = await json<{ id: string; chunk_size: number }>(await fetch(base + "/uploads",
    post({ user_id: userId, filename: file.name, size: file.size })));
  for (let offset = 0, part = 0; offset < file.size; offset += upload.chunk_size, part++) {
    const body = file.slice(offset, offset + upload.chunk_size);
    let response: Response | undefined;
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        response = await fetch(`${base}/uploads/${upload.id}/parts/${part}?user_id=${userId}`, { method: "PUT", body });
        if (response.ok || response.status < 500) break;
      } catch { if (attempt === 2) throw new Error("Upload interrupted. Please retry."); }
      await sleep(500 * (attempt + 1));
    }
    if (!response) throw new Error("Upload interrupted.");
    await json(response);
    onProgress?.(Math.round(Math.min(file.size, offset + upload.chunk_size) / file.size * 100));
  }
  return upload.id;
}
export async function runWork<T>(operation: Operation, userId: number, payload: object,
    options: { targetId?: number; uploadId?: string; onSubmitted?: (id: string) => void } = {}): Promise<T> {
  const id = crypto.randomUUID();
  const body = { id, user_id: userId, operation, target_id: options.targetId, upload_id: options.uploadId, payload };
  let job: Job<T> | undefined;
  // Reuse the same ID if the submission response was lost.
  for (let attempt = 0; attempt < 3; attempt++) {
    try { job = await json<Job<T>>(await fetch(base, post(body))); break; }
    catch (e) { if (attempt === 2) throw e; await sleep(500 * (attempt + 1)); }
  }
  if (!job) throw new Error("Unable to submit background work.");
  options.onSubmitted?.(id);
  return waitWork<T>(id, userId, job);
}
export async function waitWork<T>(id: string, userId: number, initial?: Job<T>): Promise<T> {
  let job = initial ?? await json<Job<T>>(await fetch(`${base}/${id}?user_id=${userId}`, { cache: "no-store" }));
  for (let attempt = 0; attempt < 1800; attempt++) {
    if (job.state === "succeeded") return job.result as T;
    if (job.state === "failed" || job.state === "interrupted") throw new Error(job.error || "Background work failed.");
    await sleep(1500);
    try { job = await json<Job<T>>(await fetch(`${base}/${id}?user_id=${userId}`, { cache: "no-store" })); }
    catch { await sleep(2000); }
  }
  throw new Error("Background work is still running. Check your workspace before retrying.");
}
