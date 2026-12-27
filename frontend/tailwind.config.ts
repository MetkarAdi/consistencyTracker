import type { Config } from "tailwindcss";
export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: { extend: { colors: {
    paper: "#101216", surface: "#191D24", elevated: "#252B35",
    ink: "#E8EDF5", muted: "#929CAB", accent: "#62D9F5",
    line: "rgba(146,156,171,.18)", "line-strong": "rgba(146,156,171,.32)",
    danger: "#FF9E9E", warning: "#F2C681"
  } } },
  plugins: []
} satisfies Config;
