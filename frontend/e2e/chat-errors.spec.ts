import { expect, test } from "@playwright/test";

test("chat preserves an unsent draft and reuses the submission ID after a server error", async ({ page }) => {
  const thread = { id: 7, title: "Test", messages: [], attachments: [] };
  const ids: string[] = [];
  await page.route("**/api/backend/conversations**", async route => {
    await route.fulfill({ json: route.request().method() === "GET" && !new URL(route.request().url()).pathname.endsWith("/7") ? [] : thread });
  });
  await page.route("**/api/backend/jobs", async route => {
    ids.push(route.request().postDataJSON().id);
    await route.fulfill({ status: 500, contentType: "text/plain", body: "Internal Server Error" });
  });
  await page.goto("/");
  const composer = page.getByRole("textbox", { name: "Message Consistency OS" });
  await composer.fill("Plan my study session");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.locator(".chat-error")).toContainText("server could not complete", { timeout: 15000 });
  await expect(composer).toHaveValue("Plan my study session");
  const firstAttempts = ids.length;
  await page.getByRole("button", { name: "Send message" }).click();
  await expect.poll(() => ids.length, { timeout: 15000 }).toBeGreaterThan(firstAttempts);
  await expect(page.locator(".chat-error")).toContainText("server could not complete", { timeout: 15000 });
  expect(ids.length).toBeGreaterThan(0);
  expect(new Set(ids).size).toBe(1);
});
