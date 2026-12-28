import { apiFetch } from "@/lib/api-client";
export type Health = { status: string; service: string };
export async function getHealth(): Promise<Health> {
  const base = "/api/backend";
  return apiFetch<Health>(`${base}/health`, { cache: "no-store", signal: AbortSignal.timeout(5000) });
}
