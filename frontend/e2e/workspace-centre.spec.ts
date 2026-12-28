import { expect, test } from "@playwright/test";

test("quick-add commitments retain the selected local time", async ({ browser }) => {
  const context = await browser.newContext({ timezoneId: "America/New_York" });
  const page = await context.newPage();
  const title = "Local meeting " + Date.now();
  await page.goto("http://127.0.0.1:3100/");
  await page.getByRole("button", { name: "Quick add", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Record type").selectOption("commitment");
  await dialog.getByLabel("Title", { exact: true }).fill(title);
  await dialog.getByLabel("Starts at").fill("2027-01-04T10:00");
  await dialog.getByLabel("Ends at").fill("2027-01-04T11:00");
  await dialog.getByRole("button", { name: "Save commitment" }).click();
  await expect(dialog.getByText("Saved to your workspace.")).toBeVisible();
  const response = await context.request.get("http://127.0.0.1:3100/api/backend/records/commitments?user_id=1");
  const rows = await response.json();
  const row = rows.find((r: { title: string }) => r.title === title);
  expect(row.starts_at).toMatch(/^2027-01-04T10:00/);
  await context.close();
});

test("quick add, search, audit and undo work together", async ({ page }) => {
  const title = "Centre note " + Date.now();
  await page.goto("/");
  await page.getByRole("button", { name: "Quick add", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Record type").selectOption("note");
  await dialog.getByLabel("Title", { exact: true }).fill(title);
  await dialog.getByLabel("Note", { exact: true }).fill("A searchable note");
  await dialog.getByRole("button", { name: "Save note" }).click();
  await expect(dialog.getByText("Saved to your workspace.")).toBeVisible();
  await dialog.getByRole("button", { name: "Close dialog" }).click();
  await page.keyboard.press("Control+k");
  await dialog.getByPlaceholder("Search conversations, goals, tasks…").fill(title);
  await dialog.getByRole("link", { name: new RegExp(title) }).click();
  await expect(page.getByRole("heading", { name: "Notes", exact: true })).toBeVisible();
  await page.goto("/activity-centre");
  await page.getByRole("button", { name: "Change history" }).click();
  const entry = page.locator("article").filter({ hasText: "Created note" }).first();
  await expect(entry).toBeVisible();
  page.once("dialog", d => d.accept());
  await entry.getByRole("button", { name: "Undo change" }).click();
  await expect(page.getByText(/Reverted /).first()).toBeVisible();
});

test("dashboard layout can be changed and restored", async ({ page }) => {
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Customize widgets" }).click();
  await page.getByLabel("Commitments", { exact: true }).uncheck();
  await page.getByRole("button", { name: "Move Progress up" }).click();
  await page.getByRole("button", { name: "Save layout" }).click();
  await expect(page.getByRole("button", { name: "Customize widgets" })).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Customize widgets" }).click();
  await expect(page.getByLabel("Commitments", { exact: true })).not.toBeChecked();
  await page.getByRole("button", { name: "Reset to default" }).click();
  await page.getByRole("button", { name: "Save layout" }).click();
  await expect(page.getByRole("button", { name: "Customize widgets" })).toBeVisible();
});

test("notification snooze and restore preserve pending approval", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Quick add", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Record type").selectOption("goal");
  await dialog.getByLabel("Objective").fill("Centre goal " + Date.now());
  await dialog.getByRole("button", { name: "Stage for approval" }).click();
  await expect(dialog.getByText("Goal proposal is ready for approval.")).toBeVisible();
  await dialog.getByRole("button", { name: "Close dialog" }).click();
  await page.goto("/notifications");
  const entry = page.locator("article").filter({ hasText: "Create goal" }).first();
  await entry.getByRole("button", { name: "Snooze 24h" }).click();
  await page.getByRole("button", { name: "snoozed", exact: true }).click();
  await expect(entry).toBeVisible();
  await entry.getByRole("button", { name: "Restore" }).click();
  await page.getByRole("button", { name: "inbox", exact: true }).click();
  await entry.getByRole("link", { name: "Review" }).click();
  await expect(page.getByText(/Create goal · Pending/i).first()).toBeVisible();
});
