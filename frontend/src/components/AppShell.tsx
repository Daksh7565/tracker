"use client";

import {
  BarChart3,
  Bell,
  Camera,
  CircleCheck,
  CircleSlash,
  LogOut,
  Radio,
  Sparkles,
  Users,
  WifiOff,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { SWRConfig } from "swr";

import { fetcher } from "@/lib/api";
import { clearSession, getEmail, useToken } from "@/lib/auth";
import { LiveProvider, useLive } from "@/lib/live";

import { Spinner, cx } from "./ui";

const NAV = [
  { href: "/live/", label: "Live", icon: Radio },
  { href: "/people/", label: "People", icon: Users },
  { href: "/overview/", label: "Overview", icon: BarChart3 },
  { href: "/cameras/", label: "Cameras", icon: Camera },
  { href: "/alerts/", label: "Alerts", icon: Bell, soon: true },
  { href: "/summaries/", label: "AI summaries", icon: Sparkles, soon: true },
];

/** Every page after login: checks the login, opens the live link, and draws the sidebar and top bar. */
export function AppShell({ children }: { children: React.ReactNode }) {
  const token = useToken();
  const router = useRouter();
  useEffect(() => {
    if (token === null) router.replace("/login/");
  }, [token, router]);

  if (!token) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Spinner />
      </div>
    );
  }
  return (
    <SWRConfig value={{ fetcher, shouldRetryOnError: false, keepPreviousData: true }}>
      <LiveProvider key={token} token={token}>
        <div className="flex min-h-screen">
          <Sidebar />
          <div className="flex min-w-0 flex-1 flex-col">
            <TopBar />
            <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 md:px-6">{children}</main>
          </div>
        </div>
      </LiveProvider>
    </SWRConfig>
  );
}

const isActive = (path: string, href: string) => path === href || (href === "/people/" && path.startsWith("/person"));

/** From tablet width up. On a phone the same links are a row under the top bar (PhoneNav). */
function Sidebar() {
  const path = usePathname();
  return (
    <nav className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col border-r border-hairline bg-surface px-3 py-4 md:flex">
      <div className="mb-6 px-2">
        <div className="text-sm font-semibold">Office Activity Tracker</div>
        <div className="text-xs text-ink-2">Phase 1 · video files</div>
      </div>
      <ul className="flex flex-col gap-0.5">
        {NAV.map(({ href, label, icon: Icon, soon }) => {
          const active = isActive(path, href);
          return (
            <li key={href}>
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={cx(
                  "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm",
                  active ? "bg-wash font-medium text-ink" : "text-ink-2 hover:bg-wash hover:text-ink",
                )}
              >
                <Icon className="size-4" aria-hidden />
                <span className="flex-1">{label}</span>
                {soon && <span className="rounded bg-wash px-1.5 py-0.5 text-[11px] text-ink-2">Soon</span>}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

function PhoneNav() {
  const path = usePathname();
  return (
    <nav className="border-t border-hairline md:hidden">
      <ul className="flex gap-1 overflow-x-auto px-3 py-1.5">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = isActive(path, href);
          return (
            <li key={href} className="shrink-0">
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={cx(
                  "flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-sm whitespace-nowrap",
                  active ? "bg-wash font-medium text-ink" : "text-ink-2",
                )}
              >
                <Icon className="size-4" aria-hidden />
                {label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

function TopBar() {
  const { link, status } = useLive();
  const router = useRouter();
  const w = status?.worker;
  const s = status?.session;
  return (
    <header className="sticky top-0 z-10 border-b border-hairline bg-surface/95 backdrop-blur">
      <div className="flex h-14 items-center gap-4 px-4 text-sm md:px-6">
        <div className="flex min-w-0 items-center gap-2">
          {w?.connected ? (
            <>
              <CircleCheck className="size-4 shrink-0 text-good" aria-hidden />
              <span className="font-medium whitespace-nowrap">Worker connected</span>
              <span className="hidden truncate text-ink-2 sm:inline">
                {[w.worker_id, w.device, w.fps != null && s ? `${w.fps.toFixed(1)} fps` : null]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            </>
          ) : (
            <>
              <CircleSlash className="size-4 shrink-0 text-critical" aria-hidden />
              <span className="font-medium whitespace-nowrap">{status ? "Worker not connected" : "Connecting…"}</span>
            </>
          )}
        </div>
        {s && (
          <div className="hidden items-center gap-2 border-l border-hairline pl-4 md:flex">
            <span className="relative flex size-2">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-good opacity-60" />
              <span className="relative inline-flex size-2 rounded-full bg-good" />
            </span>
            <span>
              {s.status === "starting" ? "Starting" : "Tracking"} <span className="font-medium">{s.camera_name}</span>
            </span>
          </div>
        )}
        <div className="ml-auto flex items-center gap-3">
          {link === "closed" && (
            <span className="inline-flex items-center gap-1.5 text-ink-2" title="Live link lost, reconnecting…">
              <WifiOff className="size-4 shrink-0 text-warning" aria-hidden />
              <span className="sr-only sm:not-sr-only">Live link lost, reconnecting…</span>
            </span>
          )}
          <span className="hidden text-ink-2 lg:inline">{getEmail()}</span>
          <button
            type="button"
            onClick={() => {
              clearSession();
              router.replace("/login/");
            }}
            className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 whitespace-nowrap text-ink-2 hover:bg-wash hover:text-ink"
          >
            <LogOut className="size-4" aria-hidden />
            Log out
          </button>
        </div>
      </div>
      <PhoneNav />
    </header>
  );
}
