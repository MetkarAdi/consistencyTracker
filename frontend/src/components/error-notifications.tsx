"use client";
import { useEffect, useRef, useState } from "react";
import { X, AlertCircle } from "lucide-react";
import { ApiError, reportClientError } from "@/lib/api-client";

export function ErrorNotifications() {
  const [message, setMessage] = useState("");
  const last = useRef({ key: "", time: 0 });
  useEffect(() => {
    const notify = (text: string, key: string) => {
      const now = Date.now();
      if (last.current.key === key && now - last.current.time < 30000) return;
      last.current = { key, time: now }; setMessage(text);
    };
    const api = (event: Event) => {
      const error = (event as CustomEvent<ApiError>).detail;
      notify(error.message + (error.requestId ? ` Reference ${error.requestId}.` : ""), error.endpoint + error.message);
    };
    const runtime = (event: ErrorEvent) => {
      reportClientError(event.error ?? event.message, { kind: "runtime", source: event.filename });
      notify("Something went wrong. Please try again.", "runtime");
    };
    const rejection = (event: PromiseRejectionEvent) => {
      reportClientError(event.reason, { kind: "unhandled-rejection" });
      notify("Something went wrong. Please try again.", "rejection");
    };
    window.addEventListener("api-error", api); window.addEventListener("error", runtime);
    window.addEventListener("unhandledrejection", rejection);
    return () => { window.removeEventListener("api-error", api); window.removeEventListener("error", runtime);
      window.removeEventListener("unhandledrejection", rejection); };
  }, []);
  useEffect(() => { if (!message) return; const timer = setTimeout(() => setMessage(""), 10000); return () => clearTimeout(timer); }, [message]);
  return message ? <div role="alert" className="error-toast"><AlertCircle size={19}/><span>{message}</span>
    <button className="icon-button" aria-label="Dismiss error notification" onClick={() => setMessage("")}><X size={16}/></button></div> : null;
}
