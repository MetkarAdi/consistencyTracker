"use client";
export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  return <section role="alert" className="rounded-xl border bg-surface p-6"><h1 className="text-xl font-semibold">Workspace unavailable</h1>
    <p className="my-3 text-sm text-muted">Try loading this page again.</p>
    <button className="rounded-xl border px-4 py-2" onClick={reset}>Try again</button></section>;
}
