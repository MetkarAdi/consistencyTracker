"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { Activity, BarChart3, CalendarDays, GraduationCap, LayoutDashboard, BriefcaseBusiness, Settings2, Layers3, Menu, PanelTop } from "lucide-react";
import { PwaStatus } from "@/components/pwa-status";

const nav = [
  { label: "Dashboard", href: "/", icon: LayoutDashboard },
  { label: "Office", href: "/office", icon: BriefcaseBusiness },
  { label: "University", href: "/university", icon: GraduationCap },
  { label: "Fitness", href: "/fitness", icon: Activity },
  { label: "Planner", href: "/planner", icon: CalendarDays },
  { label: "Analytics", href: "/analytics", icon: BarChart3 },
  { label: "Activity & reminders", href: "/sync", icon: PanelTop },
  { label: "Settings", href: "/settings", icon: Settings2 }
];
export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const [more, setMore] = useState(false);
  const current = nav.find(item => item.href === path)?.label ?? "Workspace";
  useEffect(() => { setMore(false); }, [path]);
  useEffect(() => {
    const escape = (e: KeyboardEvent) => { if (e.key === "Escape") setMore(false); };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, []);
  const link = ({ label, href, icon: Icon }: typeof nav[number]) =>
    <Link key={href} href={href} aria-current={path === href ? "page" : undefined}
      className="nav-link" onClick={() => setMore(false)}><Icon size={19} strokeWidth={1.7}/><span>{label}</span></Link>;
  return <div className="app-shell">
    <a href="#main-content" className="sr-only focus:not-sr-only">Skip to content</a>
    <aside className="app-sidebar">
      <Link href="/" className="mb-10 flex items-center gap-3 px-2">
        <span className="brand-mark"><Layers3 size={21} strokeWidth={1.7}/></span>
        <span className="text-[17px] font-semibold tracking-tight">Consistency <span className="text-muted">OS</span></span>
      </Link>
      <div className="nav-caption mb-3 px-3">Workspace</div>
      <nav aria-label="Workspace navigation" className="space-y-1">{nav.slice(0, 6).map(link)}</nav>
      <div className="nav-caption mb-3 mt-8 px-3">System</div>
      <nav aria-label="System navigation" className="space-y-1">{nav.slice(6).map(link)}</nav>
      <div className="mt-auto flex items-center gap-3 border-t px-2 pt-4 text-xs text-muted">
        <span className="brand-mark h-8 w-8"><Layers3 size={15}/></span><span>Personal workspace</span>
      </div>
    </aside>
    <main id="main-content" className="app-main">
      <div className="app-topbar">
        <div className="flex min-w-0 items-center gap-2 text-sm">
          <span className="hidden text-muted sm:inline">Workspace</span>
          <span className="hidden text-muted sm:inline" aria-hidden>/</span>
          <span className="font-medium">{current}</span>
        </div>
        <PwaStatus/>
      </div>
      <div className="page-content">{children}</div>
    </main>
    <nav aria-label="Mobile navigation" className="mobile-nav">
      {more && <div id="mobile-more" className="more-menu">
        {nav.slice(4).map(link)}
      </div>}
      {nav.slice(0, 4).map(link)}
      <button type="button" aria-expanded={more} aria-controls="mobile-more" onClick={() => setMore(!more)} className="more-button">
        <Menu size={20}/><span>More</span>
      </button>
    </nav>
  </div>;
}
