import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

test("analytics filters, charts and evidence-backed reports", async ({ page, request }) => {
  const backend = "http://127.0.0.1:8765";
  const name = "Analytics " + randomUUID().slice(0, 8);
  const subject = await (await request.post(backend + "/records/subjects",
    { data: { user_id: 1, name, term: "Current" } })).json();
  const topic = await (await request.post(backend + "/records/topics",
    { data: { user_id: 1, subject_id: subject.id, name: "Recorded topic" } })).json();
  const day = new Date().toISOString().slice(0, 10);
  expect((await request.post(backend + "/planning/events/academic", { data: {
    user_id: 1, topic_id: topic.id, day, mode: "revision", minutes: 45, status: "complete" } })).ok()).toBeTruthy();
  await page.goto("/analytics");
  await page.getByRole("button", { name: "Last 7 days" }).click();
  await page.getByLabel("Chart grouping").selectOption("day");
  await page.getByLabel("Subject", { exact: true }).selectOption(String(subject.id));
  await expect(page.getByText(/Recorded topic · 45 min/)).toBeVisible();
  const chart = page.locator("section.analytics-chart-panel").filter({ has: page.getByRole("heading", { name: "Topic study time" }) });
  await expect(chart.locator(".recharts-surface")).toBeVisible();
  await expect(chart.locator(".recharts-cartesian-axis").first()).toBeVisible();
  await chart.getByText("View data table").click();
  await expect(chart.getByRole("cell", { name: "0.75" }).first()).toBeVisible();
  await page.getByLabel("Use AI to rank suggestions").uncheck();
  await page.getByRole("button", { name: "Create review for selected week" }).click();
  await expect(page.getByText(/Study time: .* minutes recorded/)).toBeVisible();
});
