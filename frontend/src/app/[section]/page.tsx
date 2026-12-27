import { notFound } from "next/navigation";
import { AnalyticsWorkspace } from "@/components/analytics-workspace";
import { ScheduleWorkspace } from "@/components/schedule-workspace";
import { PlanningWorkspace } from "@/components/planning-workspace";
import { DocumentReview } from "@/components/document-review";
import { RecordEditor } from "@/components/record-editor";
const sections: Record<string, string> = {
  office: "Your workspace for work routines.",
  university: "Your workspace for study routines.",
  fitness: "Your workspace for movement routines.",
  planner: "Your workspace for planning routines.",
  analytics: "Your workspace for consistency insights.",
  settings: "Your workspace preferences."
};
export default async function Section({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  if (!(section in sections)) notFound();
  if (section === "analytics") return <AnalyticsWorkspace/>;
  return <><p className="mb-2 text-sm font-medium text-accent">Personal workspace</p>
    <h1 className="text-4xl font-semibold capitalize tracking-tight">{section}</h1>
    <p className="mt-3 text-muted">{sections[section]}</p>
    {section === "university" && <DocumentReview/>}
    {section === "university" && <PlanningWorkspace kind="academic"/>}
    {section === "fitness" && <PlanningWorkspace kind="fitness"/>}
    {section === "planner" && <ScheduleWorkspace/>}
    <RecordEditor section={section}/></>;
}
