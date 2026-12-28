export async function workspaceApi<T>(path: string, method = "GET", body?: object): Promise<T> {
  const response = await fetch("/api/backend/workspace" + path, {
    method, cache: "no-store", ...(body ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {})
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Request failed.");
  return data as T;
}
export function openQuickAdd(kind = "task") {
  window.dispatchEvent(new CustomEvent("workspace-quick-add", { detail: kind }));
}
export function workspaceChanged() {
  window.dispatchEvent(new Event("workspace-changed"));
}
