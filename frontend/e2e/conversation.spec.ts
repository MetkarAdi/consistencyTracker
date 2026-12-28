import { expect, test } from "@playwright/test";

test("conversation proposals can be edited, previewed and explicitly approved", async ({ page }) => {
  const action = { id: 8, kind: "task", title: "Read notes",
    payload: { title: "Read notes", duration_minutes: 30, status: "open" }, state: "pending", result: null as object | null };
  const thread = { id: 4, title: "Study notes", attachments: [] as object[], messages: [] as object[] };
  let approved = false;
  await page.route("**/api/backend/jobs", async route => {
    const body = route.request().postDataJSON();
    expect(body.operation).toBe("conversation.send");
    thread.messages = [
      { id: 1, role: "user", content: "Create a reading task", details: {}, actions: [] },
      { id: 2, role: "assistant", content: "Review this task.", details: { questions: [], fields: [] }, actions: [action] }
    ];
    await route.fulfill({ status: 202, json: { id: body.id, state: "succeeded", result: thread } });
  });
  await page.route("**/api/backend/conversations**", async route => {
    const path = new URL(route.request().url()).pathname.replace("/api/backend/conversations", "");
    const method = route.request().method();
    let result: unknown;
    if (path === "" && method === "GET") result = thread.messages.length ? [{ id: 4, title: thread.title }] : [];
    else if (path === "" && method === "POST") result = thread;
    else if (path === "/4/messages") {
      thread.messages = [
        { id: 1, role: "user", content: "Create a reading task", details: {}, actions: [] },
        { id: 2, role: "assistant", content: "Review this task.", details: { questions: [], fields: [] }, actions: [action] }
      ];
      result = thread;
    } else if (path.endsWith("/preview")) {
      action.payload = route.request().postDataJSON().payload;
      action.result = { table: "planning_tasks" };
      result = action;
    } else if (path.endsWith("/approve")) {
      approved = true; action.state = "approved"; action.result = { saved_id: 9 }; result = action;
    } else if (path === "/4") result = thread;
    else throw Error("Unexpected request " + path);
    await route.fulfill({ json: result });
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "What would you like to work on?" })).toBeVisible();
  await page.getByLabel("Message Consistency OS").fill("Create a reading task");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByRole("heading", { name: "Read notes" })).toBeVisible();
  await page.getByLabel("Duration Minutes").fill("45");
  await expect(page.getByRole("button", { name: "Approve & create" })).toBeDisabled();
  await page.getByRole("button", { name: "Validate & preview" }).click();
  await page.getByLabel("Confirm creation").check();
  await page.getByRole("button", { name: "Approve & create" }).click();
  await expect(page.getByText("Saved to your workspace · #9")).toBeVisible();
  expect(approved).toBeTruthy();
  expect(action.payload.duration_minutes).toBe(45);
  await page.reload();
  await expect(page.getByText("Saved to your workspace · #9")).toBeVisible();
});
