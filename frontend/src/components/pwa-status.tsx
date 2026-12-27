"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw } from "lucide-react";
import { claimReminder, dueReminders, status, sync } from "@/lib/offline";
import { useWorkspace } from "@/lib/analytics-api";

export function PwaStatus() {
  const { user } = useWorkspace();
  const [online, setOnline] = useState(true);
  const [pending, setPending] = useState(0);
  const [conflicts, setConflicts] = useState(0);
  const [error, setError] = useState("");
  const refresh = useCallback(async (force = false) => {
    const id = Number(user); if (!id) return;
    setOnline(navigator.onLine);
    try {
      if (navigator.onLine) await sync(id, force);
      const s = await status(id); setPending(s.pending); setConflicts(s.conflicts); setError("");
      window.dispatchEvent(new Event("consistency-updated"));
    } catch { setError("Sync unavailable"); }
    try {
      if ("Notification" in window && Notification.permission === "granted") {
        for (const item of await dueReminders(id)) {
          if (await claimReminder(id,item.entity_id,item.day)) {
            const title = "title" in item.payload ? item.payload.title : "Consistency OS reminder";
            const reg = "serviceWorker" in navigator ? await navigator.serviceWorker.getRegistration() : undefined;
            if (reg) await reg.showNotification(title, { icon: "/icon-192.png", body: "Consistency OS reminder" });
            else new Notification(title);
          }
        }
      }
    } catch { /* Notifications may be unavailable on this browser. */ }
  }, [user]);
  useEffect(() => {
    if ("serviceWorker" in navigator) void navigator.serviceWorker.register("/sw.js").catch(() => setError("Offline setup unavailable"));
    const update = () => { void refresh(); };
    const interval = window.setInterval(update, 30000);
    window.addEventListener("online",update); window.addEventListener("offline",update);
    window.addEventListener("consistency-sync",update); document.addEventListener("visibilitychange",update);
    update();
    return () => { clearInterval(interval); window.removeEventListener("online",update);
      window.removeEventListener("offline",update); window.removeEventListener("consistency-sync",update);
      document.removeEventListener("visibilitychange",update); };
  }, [refresh]);
  return <div className="flex items-center gap-2">
    <Link href="/sync" className="status-pill" title="Activity and reminders">
      <span className="status-dot" style={{ background: !online || error || conflicts ? "var(--muted)" : undefined }}/>
      <span>{!online ? "Offline" : error || (conflicts ? conflicts + " conflicts" : pending ? pending + " queued" : "Synced")}</span>
    </Link>
    {!online && <a className="quiet-link" href="/offline.html">Offline log</a>}
    <button className="icon-button" aria-label="Sync now" title="Sync now" onClick={() => void refresh(true)}><RefreshCw size={16}/></button>
    <span className="sr-only" role="status">{error || (online ? "Online" : "Offline")}</span>
  </div>;
}

export async function enableNotifications() {
  if (!("Notification" in window)) throw Error("Notifications are unavailable in this browser.");
  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw Error("Notification permission was not granted.");
}
