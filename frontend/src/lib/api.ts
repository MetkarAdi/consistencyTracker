export type Health = { status: string; service: string };
export async function getHealth(): Promise<Health> {
  const base = "/api/backend";
  const response = await fetch(`${base}/health`, { cache: "no-store", signal: AbortSignal.timeout(5000) });
  if (!response.ok) throw new Error("API unavailable");
  return response.json() as Promise<Health>;
}
