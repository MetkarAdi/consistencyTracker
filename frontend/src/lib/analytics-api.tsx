"use client";
import { useEffect, useState } from "react";

export function localDate(d = new Date()) {
  return [d.getFullYear(), String(d.getMonth()+1).padStart(2,"0"), String(d.getDate()).padStart(2,"0")].join("-");
}
// The app uses the single personal workspace created by the database migration.
export const WORKSPACE_USER_ID = "1";
export function useWorkspace() {
  const [zone, setZone] = useState("UTC");
  useEffect(() => {
    setZone(Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC");
  }, []);
  return { user: WORKSPACE_USER_ID, zone };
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
export const percent = (n: number | null) => n === null ? "—" : Math.round(n * 100) + "%";
