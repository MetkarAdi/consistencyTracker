import type { NextConfig } from "next";
import { loadEnvConfig } from "@next/env";
import { resolve } from "node:path";

// Load the shared project .env after Next.js has loaded frontend overrides.
const existingEnv = { ...process.env };
loadEnvConfig(resolve(process.cwd(), ".."), process.env.NODE_ENV === "development", console, true);
Object.assign(process.env, existingEnv);
const config: NextConfig = {
  devIndicators: false,
  async rewrites() {
    return [{ source: "/api/backend/:path*", destination: `${process.env.BACKEND_URL ?? "http://localhost:8000"}/:path*` }];
  }
};
export default config;
