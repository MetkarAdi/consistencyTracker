import { notFound } from "next/navigation";
import { AnalyticsWorkspace } from "@/components/analytics-workspace";
import { ScheduleWorkspace } from "@/components/schedule-workspace";
import { PlanningWorkspace } from "@/components/planning-workspace";
import { DocumentReview } from "@/components/document-review";
import { RecordEditor } from "@/components/record-editor";
const sections: Record<string, string> = {
  office: "Projects, tasks and work activity.",
  university: "Subjects, study progress and exam preparation.",
  fitness: "Training plans, workouts and recovery.",
  planner: "Commitments, flexible tasks and schedule versions.",
  analytics: "Patterns and progress across your workspace.",
  settings: "Personal workspace preferences."
};
const shortcuts: Record<string, { label: string; href: string }[]> = {
  office: [{ label: "Records", href: "#records" }, { label: "Log activity", href: "/sync#log-activity" }],
  university: [{ label: "Log study", href: "#record-progress" }, { label: "Study planning", href: "#planning" },
    { label: "Import document", href: "#document-import" }, { label: "Records", href: "#records" }],
  fitness: [{ label: "Record workout", href: "#record-progress" }, { label: "Training plans", href: "#planning" }, { label: "Records", href: "#records" }],
  planner: [{ label: "Schedule", href: "#schedule-planner" }, { label: "Records", href: "#records" }],
  settings: [{ label: "Preferences", href: "#records" }, { label: "Activity & reminders", href: "/sync" }]
};
export default async function Section({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  if (!(section in sections)) notFound();
  if (section === "analytics") return <AnalyticsWorkspace/>;
  return <><header className="page-heading">
    <p className="eyebrow mb-2">Workspace</p>
    <h1 className="display-title capitalize">{section}</h1>
    <p className="mt-2 text-muted">{sections[section]}</p>
    <nav aria-label="Page sections" className="section-tabs">{shortcuts[section]?.map(item =>
      <a key={item.href} href={item.href}>{item.label}</a>)}</nav>
    </header>
    {section === "university" && <DocumentReview/>}
    {section === "university" && <PlanningWorkspace kind="academic"/>}
    {section === "fitness" && <PlanningWorkspace kind="fitness"/>}
    {section === "planner" && <ScheduleWorkspace/>}
    <RecordEditor section={section}/></>;
}
