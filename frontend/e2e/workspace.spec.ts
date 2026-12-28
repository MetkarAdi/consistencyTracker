import { test, expect } from "@playwright/test";
import { createHash, randomUUID } from "node:crypto";

const backend = "http://127.0.0.1:8765";
test("create, edit and archive an office project", async ({ page }) => {
  const name = "Research " + randomUUID().slice(0, 8);
  await page.goto("/office");
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Description", { exact: true }).fill("Planning notes");
  await page.getByRole("button", { name: "Create record" }).click();
  const row = page.locator("article").filter({ hasText: name });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("Description", { exact: true }).fill("Updated notes");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(row).toContainText("Updated notes");
  await row.getByRole("button", { name: "Archive" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Archive record" }).click();
  await expect(row).toHaveCount(0);
});

test("record study and workout progress", async ({ page, request }) => {
  const create = async (resource: string, fields: object) => {
    const r = await request.post(backend + "/records/" + resource, { data: { user_id: 1, ...fields } });
    expect(r.ok()).toBeTruthy();
    return r.json();
  };
  const subject = await create("subjects", { name: "Algebra", term: "Current" });
  const topic = await create("topics", { subject_id: subject.id, name: "Matrices" });
  const equipment = await create("equipment", { name: "Mat" });
  const exercise = await create("exercises", { equipment_id: equipment.id, name: "Squat" });
  await page.goto("/university#record-progress");
  await page.getByLabel("Topic", { exact: true }).selectOption(String(topic.id));
  await page.getByLabel("Minutes", { exact: true }).fill("25");
  await page.getByRole("button", { name: "Record", exact: true }).click();
  await expect(page.getByRole("status").last()).toContainText("Progress recorded");
  await page.goto("/fitness#record-progress");
  await page.getByRole("button", { name: "Add set" }).click();
  await page.getByLabel("Exercise", { exact: true }).selectOption(String(exercise.id));
  await page.getByLabel("Reps", { exact: true }).fill("10");
  await page.getByRole("button", { name: "Record", exact: true }).click();
  await expect(page.getByRole("status").last()).toContainText("Progress recorded");
});

test("review an extracted document before saving", async ({ page }) => {
  const content = Buffer.from("Physics syllabus " + randomUUID());
  const fingerprint = createHash("sha256").update(content).digest("hex");
  await page.route("**/api/backend/jobs", route => route.fulfill({
    status: 202, json: { id: route.request().postDataJSON().id, state: "succeeded", result: {
      filename: "syllabus.txt", fingerprint, document: { subjects: [
      { label: "Physics", marks: null, weightage: null, topics: [], units: [], exams: [] }
    ] } } }
  }));
  await page.goto("/university#document-import");
  await page.locator('input[type="file"]').setInputFiles({ name: "syllabus.txt", mimeType: "text/plain", buffer: content });
  await page.getByRole("button", { name: "Extract" }).click();
  await expect(page.getByText("Ready for review", { exact: false })).toBeVisible();
  await page.getByLabel("Original label").fill("Physics revised");
  await page.getByLabel("I approve this academic data").check();
  await page.getByRole("button", { name: "Save approved data" }).click();
  await expect(page.getByText("Approved extraction saved.", { exact: false })).toBeVisible();
});

test("generate and approve a schedule draft", async ({ page }) => {
  await page.goto("/planner");
  await page.getByText("Scheduling inputs", { exact: true }).click();
  await page.getByRole("button", { name: "Generate draft" }).click();
  await expect(page.getByText(/Version #/)).toBeVisible({ timeout: 30000 });
  await page.getByLabel("Confirm decision on saved version").check();
  const acknowledge = page.getByLabel("Acknowledge unplanned tasks");
  if (await acknowledge.count()) await acknowledge.check();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByText("Schedule activated.", { exact: false })).toBeVisible();
});

test("review a generated study proposal before activation", async ({ page }) => {
  const draft = { id: 123, parent_id: null, state: "draft", proposal: { explanation: "Study in short sessions", blocks: [] } };
  await page.route("**/api/backend/jobs", route => route.fulfill({
    status: 202, json: { id: route.request().postDataJSON().id, state: "succeeded", result: draft }
  }));
  await page.route("**/api/backend/planning/versions/123/approve", route =>
    route.fulfill({ json: { ...draft, state: "approved" } }));
  await page.goto("/university#planning");
  await page.getByRole("button", { name: "Generate proposal" }).click();
  await expect(page.getByText("Draft generated. Review before approval.")).toBeVisible();
  const activate = page.getByRole("button", { name: "Activate" });
  await expect(activate).toBeDisabled();
  await page.getByLabel("Approve saved version").check();
  await activate.click();
  await expect(page.getByText("Version activated.")).toBeVisible();
});

test("create and approve a calculated weekly review", async ({ page, request }) => {
  const subject = await (await request.post(backend + "/records/subjects", {
    data: { user_id: 1, name: "Review subject", term: "Current" }
  })).json();
  const topic = await (await request.post(backend + "/records/topics", {
    data: { user_id: 1, subject_id: subject.id, name: "Review topic" }
  })).json();
  const session = await request.post(backend + "/records/study_sessions", {
    data: { user_id: 1, topic_id: topic.id, started_at: new Date().toISOString(), minutes: 30 }
  });
  expect(session.ok()).toBeTruthy();
  await page.goto("/analytics");
  await page.getByLabel("Use AI to rank suggestions").uncheck();
  await page.getByRole("button", { name: "Create review for selected week" }).click();
  await page.getByLabel("Confirm decision on saved suggestions").check();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByText(/Week of .* approved/)).toBeVisible();
});
