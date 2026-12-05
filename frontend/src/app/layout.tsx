import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";

// Downloaded at build time and served with the site: no request to Google from the browser.
const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });

export const metadata: Metadata = {
  title: "Office Activity Tracker",
  description: "Who is working, on the phone, idle or away, and for how long.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={inter.variable}>
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
