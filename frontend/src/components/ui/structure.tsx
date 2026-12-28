import Link from "next/link";
import { ArrowUpRight, Inbox } from "lucide-react";

export function PanelHeader({ title, icon, href, link }: { title: string; icon?: React.ReactNode; href?: string; link?: string }) {
  return <div className="panel-heading">
    <h2 className="flex items-center gap-2.5 text-base font-semibold tracking-tight">
      {icon && <span className="panel-icon">{icon}</span>}{title}
    </h2>
    {href && <Link href={href} className="quiet-link">{link || "View"} <ArrowUpRight size={14}/></Link>}
  </div>;
}
export function EmptyState({ title, detail, href, action }: { title: string; detail: string; href?: string; action?: string }) {
  return <div className="empty-state"><span className="empty-icon"><Inbox size={18} strokeWidth={1.6} aria-hidden/></span>
    <div><p className="font-medium text-ink">{title}</p>
    <p className="mt-1 max-w-md">{detail}</p>
    {href && <Link className="quiet-link mt-3 text-accent" href={href}>{action || "Open"} <ArrowUpRight size={14}/></Link>}</div>
  </div>;
}
