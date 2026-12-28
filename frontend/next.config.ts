import type { NextConfig } from "next";
import { loadEnvConfig } from "@next/env";
import { resolve } from "node:path";

// Load the shared project .env after Next.js has loaded frontend overrides.
const existingEnv = { ...process.env };
loadEnvConfig(resolve(process.cwd(), ".."), process.env.NODE_ENV === "development", console, true);
Object.assign(process.env, existingEnv);
const backend = process.env.BACKEND_URL?.replace(/\/+$/, "");
if (process.env.VERCEL_ENV === "production" && !backend) {
  throw new Error("BACKEND_URL is required for the production build.");
}
const config: NextConfig = {
  devIndicators: false,
  outputFileTracingRoot: resolve(process.cwd()),
  async rewrites() {
    return [{ source: "/api/backend/:path*", destination: `${backend ?? "http://localhost:8000"}/:path*` }];
  }
};
export default config;
