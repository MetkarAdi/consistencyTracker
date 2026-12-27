export default function Loading() {
  return <div role="status" className="animate-pulse space-y-4" aria-label="Loading workspace">
    <div className="h-9 w-48 rounded bg-elevated"/><div className="h-32 rounded-xl bg-elevated"/>
  </div>;
}
