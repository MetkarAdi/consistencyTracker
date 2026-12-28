import { apiFetch } from "@/lib/api-client";
export async function workspaceApi<T>(path: string, method = "GET", body?: object): Promise<T> {
  return apiFetch<T>("/api/backend/workspace" + path, {
    method, cache: "no-store", ...(body ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {})
  });
}
export function openQuickAdd(kind = "task") {
  window.dispatchEvent(new CustomEvent("workspace-quick-add", { detail: kind }));
}
export function workspaceChanged() {
  window.dispatchEvent(new Event("workspace-changed"));
}
