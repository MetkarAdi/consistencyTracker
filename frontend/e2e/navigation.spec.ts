import { expect, test } from "@playwright/test";

test("navigation remains usable across sidebar and bottom navigation", async ({ page }) => {
  await page.goto("/");
  const width = page.viewportSize()?.width ?? 1280;
  if (width >= 1024) {
    await page.getByRole("button", { name: "Collapse sidebar" }).click();
    await expect(page.getByRole("button", { name: "Expand sidebar" })).toBeVisible();
    await page.reload();
    await expect(page.getByRole("button", { name: "Expand sidebar" })).toBeVisible();
    await page.getByRole("link", { name: "University" }).first().click();
    await expect(page.getByRole("heading", { name: "University", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Expand sidebar" }).click();
  } else {
    await page.getByRole("button", { name: "More" }).click();
    await expect(page.getByRole("navigation", { name: "Mobile navigation" }).getByRole("link", { name: "Analytics" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: "More" })).toHaveAttribute("aria-expanded", "false");
    await page.getByRole("button", { name: "More" }).click();
    await page.getByRole("navigation", { name: "Mobile navigation" }).getByRole("link", { name: "Analytics" }).click();
    await expect(page.getByRole("heading", { name: "Analytics", exact: true })).toBeVisible();
  }
});
