import { expect, test } from "@playwright/test";

test("progression is opt-in and challenges require acceptance", async ({ page }) => {
  await page.goto("/progression");
  await page.getByLabel("Enable progression").check();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByRole("heading", { name: "Overall progression" })).toBeVisible();
  const generate = page.getByRole("button", { name: "Generate challenges" });
  if (await generate.isVisible()) {
    await generate.click();
    await expect(page.getByRole("button", { name: "Accept challenge" })).toHaveCount(3);
    await page.getByRole("button", { name: "Accept challenge" }).first().click();
  }
  await expect(page.getByRole("button", { name: "Accept challenge" })).toHaveCount(2);
  await page.getByLabel("Enable progression").uncheck();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByRole("heading", { name: "Overall progression" })).toHaveCount(0);
});
