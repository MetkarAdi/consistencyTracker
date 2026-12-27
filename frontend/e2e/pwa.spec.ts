import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";
const backend = "http://127.0.0.1:8765";

test("offline activity survives reload and syncs", async ({ page, context, request }) => {
  const u = await request.post(backend + "/records/users", { data: { display_name: "Browser test" } });
  const user = (await u.json()).id;
  await page.goto("/sync");
  await page.waitForFunction(() => !!navigator.serviceWorker.controller);
  await page.getByLabel("Workspace user ID").fill(String(user));
  await expect(page.getByLabel("Workspace user ID")).toHaveValue(String(user));
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  await page.waitForFunction(() => !!navigator.serviceWorker.controller);
  await context.setOffline(true);
  await page.goto("/");
  await expect(page.getByText("Offline activity log")).toBeVisible();
  await page.getByLabel("Workspace user ID").fill(String(user));
  await page.getByLabel("Area").selectOption("university");
  await page.getByLabel("Minutes").fill("35");
  await page.getByRole("button", { name: "Save to outbox" }).click();
  await expect(page.getByRole("status")).toContainText("Saved locally");
  await page.reload();
  await context.setOffline(false);
  await page.goto("/sync");
  await page.getByRole("button", { name: "Sync now" }).first().click();
  await expect.poll(async () => {
    const r = await request.get(backend + "/sync/changes?user_id=" + user);
    return (await r.json()).changes.length;
  }).toBe(1);
  await expect(page.getByText(/university · 35 min/)).toBeVisible();
});

test("reminder changes detect a concurrent revision", async ({ page, context, request }) => {
  const u = await request.post(backend + "/records/users", { data: { display_name: "Conflict test" } });
  const user = (await u.json()).id;
  await page.goto("/sync");
  await page.waitForFunction(() => !!navigator.serviceWorker.controller);
  await page.getByLabel("Workspace user ID").fill(String(user));
  await expect(page.getByLabel("Workspace user ID")).toHaveValue(String(user));
  await page.getByRole("button", { name: "Add reminder" }).click();
  await page.getByRole("button", { name: "Sync now" }).first().click();
  let changes: { entity_id: string; revision: number; payload: object }[] = [];
  await expect.poll(async () => {
    const r = await request.get(backend + "/sync/changes?user_id=" + user);
    changes = (await r.json()).changes; return changes.length;
  }).toBe(1);
  await context.setOffline(true);
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  await page.getByLabel("Title", { exact: true }).fill("Local reminder");
  await page.getByRole("button", { name: "Save reminder" }).click();
  const c = changes[0];
  const r = await request.post(backend + "/sync/push", { data: { user_id: user, operations: [{
    operation_id: randomUUID(), entity_id: c.entity_id, kind: "reminder", base_revision: c.revision,
    payload: { ...c.payload, title: "Cloud reminder" }
  }] } });
  expect(r.ok()).toBeTruthy();
  await context.setOffline(false);
  await page.getByRole("button", { name: "Sync now" }).first().click();
  await expect(page.getByRole("button", { name: "Keep local" })).toBeVisible();
  await page.getByRole("button", { name: "Use cloud" }).click();
  await expect(page.getByText(/Cloud reminder/)).toBeVisible();
});

test("install assets and navigation are available", async ({ page, request }, testInfo) => {
  const manifest = await request.get("/manifest.webmanifest");
  expect(manifest.ok()).toBeTruthy();
  const body = await manifest.json();
  expect(body.display).toBe("standalone");
  for (const icon of body.icons) expect((await request.get(icon.src)).ok()).toBeTruthy();
  await page.goto("/");
  await page.waitForFunction(() => !!navigator.serviceWorker.controller);
  if (testInfo.project.name === "android-layout") {
    await page.getByRole("button", { name: "More" }).click();
    await page.getByRole("link", { name: "Analytics" }).click();
  } else {
    await page.getByRole("link", { name: "Analytics" }).click();
  }
  await expect(page.getByRole("heading", { name: "Analytics" })).toBeVisible();
});
