import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Office Activity Tracker",
  description: "Who is working, on the phone, idle or away, and for how long.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
