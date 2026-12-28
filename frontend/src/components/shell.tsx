"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { Activity, BarChart3, CalendarDays, GraduationCap, LayoutDashboard, BriefcaseBusiness, Settings2, Layers3, Menu, PanelTop, PanelLeftClose, PanelLeftOpen, X, ChevronRight, CircleUserRound, MessagesSquare, Brain, Workflow, Bell, TrendingUp, Search, Plus, Radar, NotebookPen } from "lucide-react";
import { PwaStatus } from "@/components/pwa-status";
import { WorkspaceTools } from "@/components/workspace-tools";
import { openQuickAdd } from "@/lib/workspace-api";
import { apiFetch } from "@/lib/api-client";
import { ErrorNotifications } from "@/components/error-notifications";

const nav = [
  { label: "Conversation", href: "/", icon: MessagesSquare },
  { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
  { label: "Office", href: "/office", icon: BriefcaseBusiness },
  { label: "University", href: "/university", icon: GraduationCap },
  { label: "Fitness", href: "/fitness", icon: Activity },
  { label: "Planner", href: "/planner", icon: CalendarDays },
  { label: "Analytics", href: "/analytics", icon: BarChart3 },
  { label: "Personal context", href: "/context", icon: Brain },
  { label: "Automations", href: "/automations", icon: Workflow },
  { label: "AI activity centre", href: "/activity-centre", icon: Radar },
  { label: "Notes", href: "/notes", icon: NotebookPen },
  { label: "Progression", href: "/progression", icon: TrendingUp },
  { label: "Activity & reminders", href: "/sync", icon: PanelTop },
  { label: "Settings", href: "/settings", icon: Settings2 }
];

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const [more, setMore] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [unread, setUnread] = useState(0);
  const [toolsReady, setToolsReady] = useState(false);
  useEffect(() => { setToolsReady(true); }, []);
  useEffect(() => {
    const refresh = () => { void apiFetch<{ state: string }[]>("/api/backend/workspace/notifications?user_id=1", { cache: "no-store" })
      .then((items: { state: string }[]) =>
        setUnread(items.filter(n => n.state === "unread").length)).catch(() => {}); };
    refresh();
    const timer = setInterval(refresh, 60000);
    window.addEventListener("automation-notices-changed", refresh);
    window.addEventListener("workspace-changed", refresh);
    return () => { clearInterval(timer); window.removeEventListener("automation-notices-changed", refresh); window.removeEventListener("workspace-changed", refresh); };
  }, []);
  useEffect(() => {
    try { setCollapsed(localStorage.getItem("consistency-sidebar") === "collapsed"); } catch {}
  }, []);
  useEffect(() => { setMore(false); }, [path]);
  useEffect(() => {
    const escape = (e: KeyboardEvent) => { if (e.key === "Escape") setMore(false); };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, []);
  const toggleSidebar = () => {
    const next = !collapsed;
    setCollapsed(next);
    try { localStorage.setItem("consistency-sidebar", next ? "collapsed" : "expanded"); } catch {}
  };
  const link = ({ label, href, icon: Icon }: typeof nav[number]) =>
    <Link key={href} href={href} aria-label={label} title={collapsed ? label : undefined}
      aria-current={path === href ? "page" : undefined} className="nav-link" onClick={() => setMore(false)}>
      <Icon size={19} strokeWidth={1.7} aria-hidden/><span>{label}</span>
    </Link>;
  const current = nav.find(item => item.href === path)?.label ?? "Workspace";
  return <div className={"app-shell" + (collapsed ? " sidebar-collapsed" : "")}>
    <a href="#main-content" className="skip-link">Skip to content</a>
    <aside className="app-sidebar" aria-label="Application sidebar">
      <div className="sidebar-brand">
        <Link href="/" className="brand-link" aria-label="Consistency OS home">
          <span className="brand-mark"><Layers3 size={22} strokeWidth={1.7}/></span>
          <span className="brand-name">Consistency <b>OS</b></span>
        </Link>
        <button type="button" className="sidebar-toggle" onClick={toggleSidebar}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!collapsed}>
          {collapsed ? <PanelLeftOpen size={19}/> : <PanelLeftClose size={18}/>}
        </button>
      </div>
      <div className="sidebar-scroll">
        <div className="nav-caption">Workspace</div>
        <nav aria-label="Workspace navigation" className="sidebar-nav">{nav.slice(0, 8).map(link)}</nav>
        <div className="nav-caption system-caption">System</div>
        <nav aria-label="System navigation" className="sidebar-nav">{nav.slice(8).map(link)}</nav>
      </div>
      <div className="sidebar-profile">
        <span className="profile-icon"><CircleUserRound size={21}/></span>
        <span className="profile-copy"><strong>Personal workspace</strong><small>Local workspace</small></span>
      </div>
    </aside>
    <main id="main-content" className="app-main">
      <div className="app-topbar">
        <div className="breadcrumb"><span className="mobile-brand"><Layers3 size={19}/></span>
          <span className="breadcrumb-root">Workspace</span><ChevronRight size={14} className="breadcrumb-divider" aria-hidden/>
          <span className="breadcrumb-current">{current}</span>
        </div>
        <div className="flex items-center gap-2">
          <button className="icon-button" disabled={!toolsReady} aria-label="Search workspace (Ctrl+K)" title="Search (Ctrl+K)"
            onClick={() => window.dispatchEvent(new Event("workspace-search"))}><Search size={18}/></button>
          <button className="icon-button" disabled={!toolsReady} aria-label="Quick add" title="Quick add" onClick={() => openQuickAdd()}><Plus size={19}/></button>
          <Link href="/notifications" className="icon-button" aria-label={`Notifications, ${unread} unread`}>
          <Bell size={18}/>{unread > 0 && <span className="automation-badge">{unread > 99 ? "99+" : unread}</span>}</Link><PwaStatus/></div>
      </div>
      <div className="page-content">{children}</div>
    </main>
    <nav aria-label="Mobile navigation" className="mobile-nav">
      {more && <div id="mobile-more" className="more-menu">{nav.slice(4).map(link)}</div>}
      {nav.slice(0, 4).map(link)}
      <button type="button" aria-expanded={more} aria-controls="mobile-more" onClick={() => setMore(!more)} className="more-button">
        {more ? <X size={20}/> : <Menu size={20}/>}<span>More</span>
      </button>
    </nav>
    <WorkspaceTools/>
    <ErrorNotifications/>
  </div>;
}
