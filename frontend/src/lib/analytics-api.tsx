"use client";
import { useEffect, useState } from "react";

export function localDate(d = new Date()) {
  return [d.getFullYear(), String(d.getMonth()+1).padStart(2,"0"), String(d.getDate()).padStart(2,"0")].join("-");
}
export function useWorkspace() {
  const [user, setUser] = useState("1");
  const [zone, setZone] = useState("UTC");
  useEffect(() => {
    setUser(localStorage.getItem("consistency-user") || "1");
    setZone(Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC");
    const update = () => setUser(localStorage.getItem("consistency-user") || "1");
    window.addEventListener("consistency-user", update);
    window.addEventListener("storage", update);
    return () => { window.removeEventListener("consistency-user", update); window.removeEventListener("storage", update); };
  }, []);
  function changeUser(id: string) { setUser(id); localStorage.setItem("consistency-user", id);
    window.dispatchEvent(new Event("consistency-user")); }
  return { user, changeUser, zone };
}
export async function analyticsApi(path: string, body?: object) {
  const response = await fetch("/api/backend/analytics" + path, body ? {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
  } : { cache: "no-store" });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Request failed.");
  return result;
}
export const query = (user: string, zone: string) => "user_id=" + encodeURIComponent(user) + "&timezone_name=" + encodeURIComponent(zone);
export function WorkspaceInput({ user, changeUser }: { user: string; changeUser: (id: string) => void }) {
  return <label className="text-sm text-muted">Workspace user ID <input className="ml-2 w-20 rounded-lg border bg-white px-2 py-1 text-ink"
    type="number" min="1" value={user} onChange={e => changeUser(e.target.value)}/></label>;
}
export const percent = (n: number | null) => n === null ? "—" : Math.round(n * 100) + "%";
