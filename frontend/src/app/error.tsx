"use client";
import { useEffect } from "react";
import { reportClientError } from "@/lib/api-client";

export default function WorkspaceError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => { reportClientError(error, { kind: "render", reference: error.digest }); }, [error]);
  return <main className="ui-panel space-y-3" role="alert"><h1>Something went wrong</h1>
    <p>This page could not be displayed. Please try again.</p>
    <button className="ui-button primary-action" onClick={reset}>Try again</button></main>;
}
