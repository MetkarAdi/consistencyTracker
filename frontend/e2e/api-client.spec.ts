import { expect, test } from "@playwright/test";
import { apiFetch, ApiError } from "../src/lib/api-client";

test("API client handles success, HTTP errors, invalid bodies and network failure", async () => {
  const originalFetch = globalThis.fetch;
  const originalError = console.error;
  const logs: unknown[][] = [];
  console.error = (...args) => { logs.push(args); };
  const json = (body: string, status: number) => new Response(body, { status, headers: { "content-type": "application/json", "x-request-id": "test-id" } });
  try {
    globalThis.fetch = async () => json('{"ok":true}', 200);
    await expect(apiFetch("/test")).resolves.toEqual({ ok: true });
    for (const [response, status, message] of [
      [json('{"detail":"Invalid input"}', 422), 422, "Invalid input"],
      [new Response("Internal Server Error", { status: 500, headers: { "content-type": "text/plain" } }), 500, "server"],
      [json("{broken", 200), 200, "invalid response"],
      [new Response("unexpected", { status: 200 }), 200, "unexpected response"],
      [json('{"detail":"AI is unavailable. Your message was saved.","error":{"code":"ai_unavailable"}}', 503), 503, "AI is unavailable"]
    ] as const) {
      globalThis.fetch = async () => response;
      try { await apiFetch("/test"); throw Error("Expected failure"); }
      catch (e) { expect(e).toBeInstanceOf(ApiError); expect((e as ApiError).status).toBe(status); expect((e as Error).message).toContain(message); }
    }
    globalThis.fetch = async () => { throw new TypeError("Failed to fetch"); };
    await expect(apiFetch("/test")).rejects.toThrow("Cannot reach the server");
    expect(logs).toHaveLength(6);
  } finally { globalThis.fetch = originalFetch; console.error = originalError; }
});
