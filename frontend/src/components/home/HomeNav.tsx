"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { Logo } from "@/components/Logo";
import { cx } from "@/components/ui";
import { useToken } from "@/lib/auth";

const LINK = "inline-flex items-center justify-center gap-2 rounded-lg px-4 font-medium shadow-card transition-colors focus-visible:outline-2 focus-visible:outline-offset-2";

/** "Log in", or "Open dashboard" when this browser is already logged in. `tone="white"` on brand colour. */
export function DashboardLink({
  size = "md",
  tone = "brand",
  className,
}: {
  size?: "md" | "lg";
  tone?: "brand" | "white";
  className?: string;
}) {
  const token = useToken();
  return (
    <Link
      href={token ? "/live/" : "/login/"}
      className={cx(
        LINK,
        tone === "brand" ? "bg-brand text-white hover:bg-brand-hover focus-visible:outline-brand" : "bg-white text-brand hover:bg-white/90 focus-visible:outline-white",
        size === "lg" ? "h-11 px-5" : "h-9 text-sm",
        className,
      )}
    >
      {token ? "Open dashboard" : "Log in"}
      <ArrowRight className="size-4" aria-hidden />
    </Link>
  );
}

export function HomeNav() {
  return (
    <header className="sticky top-0 z-20 border-b border-hairline bg-surface/80 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-6">
        <Link href="/" className="rounded-lg focus-visible:outline-2 focus-visible:outline-brand">
          <Logo />
        </Link>
        <nav aria-label="Sections" className="ml-auto hidden items-center gap-6 text-sm text-ink-2 md:flex">
          <a href="#how" className="hover:text-ink">
            How it works
          </a>
          <a href="#states" className="hover:text-ink">
            Activity states
          </a>
          <a href="#privacy" className="hover:text-ink">
            Privacy
          </a>
        </nav>
        <DashboardLink className="ml-auto md:ml-0" />
      </div>
    </header>
  );
}
