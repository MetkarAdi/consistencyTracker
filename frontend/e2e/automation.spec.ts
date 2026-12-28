import { expect, test } from "@playwright/test";

test("configure, enable and pause a background monitor", async ({ page }, testInfo) => {
  await page.goto("/automations");
  await page.getByRole("button", { name: "Automations", exact: true }).click();
  await page.getByRole("button", { name: "New", exact: true }).click();
  await page.getByLabel("Type").selectOption("monitor");
  await page.getByLabel("Name", { exact: true }).fill("Monitor " + testInfo.project.name);
  await page.getByLabel("Permission").selectOption("recommend");
  await page.getByLabel("Subject inactivity (days)").fill("5");
  await page.getByRole("button", { name: "Save automation" }).click();
  const row = page.locator("article").filter({ hasText: "Monitor " + testInfo.project.name });
  await expect(row.getByText(/Proactive monitoring.*Paused/)).toBeVisible();
  await row.getByRole("button", { name: "Enable" }).click();
  await expect(row.getByText(/Proactive monitoring.*Enabled/)).toBeVisible();
  await row.getByRole("button", { name: "Pause" }).click();
  await expect(row.getByText(/Proactive monitoring.*Paused/)).toBeVisible();
  await row.getByRole("button", { name: "Runs" }).click();
  // The worker may complete the first monitoring run before the pause.
  await expect(row.getByLabel("Automation run history")).toBeVisible();
});
