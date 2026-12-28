import type { Metadata, Viewport } from "next";
import "./fonts.css";
import "./globals.css";
import "./design-system.css";
import "./conversation.css";
import { Shell } from "@/components/shell";
export const metadata: Metadata = {
  title: "Consistency OS",
  description: "A personal workspace for building consistent routines.",
  manifest: "/manifest.webmanifest",
  icons: { icon: "/icon.svg" }
};
export const viewport: Viewport = { themeColor: "#101216", width: "device-width", initialScale: 1 };
export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body><Shell>{children}</Shell></body></html>;
}
