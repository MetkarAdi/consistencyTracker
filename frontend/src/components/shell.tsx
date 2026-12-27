"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { Activity, BarChart3, CalendarDays, GraduationCap, LayoutDashboard, BriefcaseBusiness, Settings, Sprout, Menu } from "lucide-react";
import { PwaStatus } from "@/components/pwa-status";
import { cn } from "@/lib/utils";
const nav = [
  { label: "Dashboard", href: "/", icon: LayoutDashboard },
  { label: "Office", href: "/office", icon: BriefcaseBusiness },
  { label: "University", href: "/university", icon: GraduationCap },
  { label: "Fitness", href: "/fitness", icon: Activity },
  { label: "Planner", href: "/planner", icon: CalendarDays },
  { label: "Analytics", href: "/analytics", icon: BarChart3 },
  { label: "Settings", href: "/settings", icon: Settings }
];
export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const [more, setMore] = useState(false);
  useEffect(() => { setMore(false); }, [path]);
  useEffect(() => {
    const escape = (e: KeyboardEvent) => { if (e.key === "Escape") setMore(false); };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, []);
  const links = (mobile: boolean) => nav.map(({ label, href, icon: Icon }) =>
    <Link key={href} href={href} aria-current={path === href ? "page" : undefined}
      className={cn("flex items-center gap-3 rounded-xl text-muted hover:bg-stone-100", mobile ? "flex-col gap-1 px-2 py-2 text-[10px]" : "px-4 py-3 text-sm font-medium", path === href && "bg-green-100 text-green-900")}>
      <Icon size={mobile ? 19 : 20} strokeWidth={1.8} /><span>{label}</span>
    </Link>);
  return <div className="min-h-screen bg-paper text-ink">
    <aside className="fixed inset-y-0 left-0 hidden w-60 flex-col border-r border-stone-200 bg-white px-4 py-7 lg:flex">
      <Link href="/" className="mb-10 flex items-center gap-3 px-2"><span className="rounded-2xl bg-accent p-2.5 text-white"><Sprout size={24}/></span><span className="text-xl font-bold tracking-tight">Consistency OS</span></Link>
      <div className="mb-3 px-4 text-xs font-semibold uppercase tracking-widest text-muted">Workspace</div>
      <nav className="flex flex-col gap-1">{links(false)}</nav>
      <div className="mt-auto px-4 text-xs text-muted">Personal workspace</div>
    </aside>
    <main className="mx-auto max-w-screen-2xl px-4 pb-28 pt-6 sm:px-8 lg:ml-60 lg:px-12 lg:pb-12 lg:pt-10"><PwaStatus/>{children}</main>
    <nav aria-label="Mobile navigation" className="fixed inset-x-0 bottom-0 z-10 border-t border-stone-200 bg-white px-2 pb-[env(safe-area-inset-bottom)] lg:hidden">
      {more && <div id="mobile-more" className="absolute bottom-full right-2 mb-2 w-48 space-y-1 rounded-2xl border bg-white p-2 shadow-lg">
        {[...nav.slice(4), { label: "Activity & reminders", href: "/sync", icon: Activity }].map(({ label, href, icon: Icon }) =>
          <Link key={href} href={href} onClick={() => setMore(false)} aria-current={path === href ? "page" : undefined}
            className="flex items-center gap-2 rounded-lg px-3 py-3 text-sm hover:bg-stone-100"><Icon size={18}/>{label}</Link>)}
      </div>}
      <div className="grid grid-cols-5">
        {nav.slice(0,4).map(({ label, href, icon: Icon }) => <Link key={href} href={href}
          aria-current={path === href ? "page" : undefined}
          className={cn("flex min-h-14 flex-col items-center justify-center gap-1 rounded-xl px-1 text-[11px] text-muted",
            path === href && "bg-green-100 text-green-900")}><Icon size={20}/>{label}</Link>)}
        <button aria-expanded={more} aria-controls="mobile-more" onClick={() => setMore(!more)}
          className="flex min-h-14 flex-col items-center justify-center gap-1 rounded-xl text-[11px] text-muted"><Menu size={20}/>More</button>
      </div>
    </nav>
  </div>;
}
