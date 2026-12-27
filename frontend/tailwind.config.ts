import type { Config } from "tailwindcss";
export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: { extend: { colors: { ink: "#202924", muted: "#6b776e", accent: "#39745b", paper: "#f7f8f4" } } },
  plugins: []
} satisfies Config;
