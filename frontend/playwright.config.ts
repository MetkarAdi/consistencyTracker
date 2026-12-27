import { defineConfig, devices } from "@playwright/test";
import { resolve } from "node:path";
import { existsSync } from "node:fs";
const python = existsSync("../backend/.venv/Scripts/python.exe")
  ? "../backend/.venv/Scripts/python.exe" : "../backend/.venv/bin/python";
export default defineConfig({
  testDir: "./e2e",
  timeout: 60000,
  workers: 1,
  use: { baseURL: "http://127.0.0.1:3100", serviceWorkers: "allow" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "android-layout", use: { ...devices["Pixel 7"], defaultBrowserType: "chromium" } }
  ],
  webServer: [
    { command: '"' + resolve(python) + '" "' + resolve("../backend/scripts/e2e_server.py") + '"', url: "http://127.0.0.1:8765/health", reuseExistingServer: false, timeout: 120000 },
    { command: "npm run dev -- --hostname 127.0.0.1 --port 3100", url: "http://127.0.0.1:3100",
      env: { BACKEND_URL: "http://127.0.0.1:8765" }, reuseExistingServer: false, timeout: 120000 }
  ]
});
