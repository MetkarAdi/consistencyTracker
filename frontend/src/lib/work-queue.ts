import { apiFetch, ApiError, failApi } from "@/lib/api-client";
type Job<T> = { id: string; state: "queued" | "running" | "succeeded" | "failed" | "interrupted";
  result: T | null; error: string | null };
export type Operation = "conversation.send" | "conversation.retry" | "conversation.attach" |
  "documents.extract" | "documents.approve_original" | "planning.generate" | "analytics.report" | "progression.challenges";
const base = "/api/backend/jobs";
const sleep = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));
function post(body: object) {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}
export async function uploadForWork(file: File, userId: number, onProgress?: (percent: number) => void): Promise<string> {
  const upload = await apiFetch<{ id: string; chunk_size: number }>(base + "/uploads",
    post({ user_id: userId, filename: file.name, size: file.size }));
  for (let offset = 0, part = 0; offset < file.size; offset += upload.chunk_size, part++) {
    const body = file.slice(offset, offset + upload.chunk_size);
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        await apiFetch(`${base}/uploads/${upload.id}/parts/${part}?user_id=${userId}`, { method: "PUT", body });
        break;
      } catch (e) { if (attempt === 2 || (e instanceof ApiError && !e.retryable)) throw e; }
      await sleep(500 * (attempt + 1));
    }
    onProgress?.(Math.round(Math.min(file.size, offset + upload.chunk_size) / file.size * 100));
  }
  return upload.id;
}
export async function runWork<T>(operation: Operation, userId: number, payload: object,
    options: { id?: string; targetId?: number; uploadId?: string; onSubmitted?: (id: string) => void } = {}): Promise<T> {
  const id = options.id ?? crypto.randomUUID();
  const body = { id, user_id: userId, operation, target_id: options.targetId, upload_id: options.uploadId, payload };
  let job: Job<T> | undefined;
  // Reuse the same ID if the submission response was lost.
  for (let attempt = 0; attempt < 3; attempt++) {
    try { job = await apiFetch<Job<T>>(base, post(body)); break; }
    catch (e) { if (attempt === 2 || (e instanceof ApiError && !e.retryable)) throw e; await sleep(500 * (attempt + 1)); }
  }
  if (!job) throw new Error("Unable to submit background work.");
  options.onSubmitted?.(id);
  return waitWork<T>(id, userId, job);
}
export async function waitWork<T>(id: string, userId: number, initial?: Job<T>): Promise<T> {
  let job = initial ?? await apiFetch<Job<T>>(`${base}/${id}?user_id=${userId}`, { cache: "no-store" });
  let failures = 0;
  for (let attempt = 0; attempt < 1800; attempt++) {
    if (job.state === "succeeded") return job.result as T;
    if (job.state === "failed" || job.state === "interrupted") return failApi(
      new ApiError(job.error || "Background work failed.", null, `${base}/${id}`), { kind: "job", state: job.state });
    await sleep(1500);
    try { job = await apiFetch<Job<T>>(`${base}/${id}?user_id=${userId}`, { cache: "no-store" }); failures = 0; }
    catch (e) { if (++failures >= 3 || (e instanceof ApiError && !e.retryable)) throw e; await sleep(2000); }
  }
  throw new Error("Background work is still running. Check your workspace before retrying.");
}
