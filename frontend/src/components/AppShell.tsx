"use client";

import {
  Bell,
  Camera,
  ChartColumn,
  CircleQuestionMark,
  LogOut,
  Radio,
  Sparkles,
  Users,
  WifiOff,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef } from "react";
import { SWRConfig } from "swr";

import { api, fetcher } from "@/lib/api";
import { clearSession, getEmail, useToken } from "@/lib/auth";
import { CameraFeedProvider } from "@/lib/cameraFeed";
import { LiveProvider, useLive } from "@/lib/live";
import { ToastProvider, useToast } from "@/lib/toast";
import type { Session } from "@/lib/types";

import { Logo, LogoMark } from "./Logo";
import { Spinner, cx } from "./ui";

const LIVE = { href: "/live/", label: "Live", icon: Radio };
const PEOPLE = { href: "/people/", label: "People", icon: Users };
const OVERVIEW = { href: "/overview/", label: "Overview", icon: ChartColumn };
const CAMERAS = { href: "/cameras/", label: "Cameras", icon: Camera };
const ALERTS = { href: "/alerts/", label: "Alerts", icon: Bell };
const SUMMARIES = { href: "/summaries/", label: "AI summaries", icon: Sparkles };

const GROUPS = [
  { label: "Monitor", items: [LIVE, PEOPLE, OVERVIEW] },
  { label: "Setup", items: [CAMERAS] },
  { label: "Coming soon", items: [ALERTS, SUMMARIES] },
];
const NAV = GROUPS.flatMap((g) => g.items);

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
        <ToastProvider>
          <CameraFeedProvider>
            <SessionNotices />
            <div className="flex min-h-screen">
              <Sidebar />
              <div className="flex min-w-0 flex-1 flex-col">
                <TopBar />
                <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 md:px-8 md:py-8">{children}</main>
              </div>
            </div>
          </CameraFeedProvider>
        </ToastProvider>
      </LiveProvider>
    </SWRConfig>
  );
}

/** A toast when a session ends by itself (camera error, video ended, worker gone), on whatever page is open.
 *  Stops and switches made here already have their own toast. The Live page says the same in "Last run". */
function SessionNotices() {
  const { status } = useLive();
  const toast = useToast();
  const was = useRef<string | null>(null);
  const id = status?.session?.id ?? null;
  useEffect(() => {
    if (!status) return; // no news yet (connecting): nothing has ended
    const ended = was.current;
    was.current = id;
    if (!ended || ended === id) return;
    api<Session[]>("/api/sessions?limit=3")
      .then((list) => {
        const s = list.find((x) => x.id === ended);
        if (s?.end_reason === "error") toast({ tone: "error", title: `${s.camera_name} stopped`, body: s.error ?? undefined });
        else if (s?.end_reason === "worker_lost") toast({ tone: "error", title: `${s.camera_name} stopped`, body: "The worker stopped answering." });
        else if (s?.end_reason === "video_ended") toast({ tone: "info", title: `${s.camera_name} finished`, body: "The video ended." });
      })
      .catch(() => {}); // only a notice: the Live page shows the same
  }, [status, id, toast]);
  return null;
}

const isActive = (path: string, href: string) => path === href || (href === "/people/" && path.startsWith("/person"));

/** From tablet width up. On a phone the same links are a row under the top bar (PhoneNav). */
function Sidebar() {
  const path = usePathname();
  return (
    <nav aria-label="Main" className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col bg-nav px-3 py-5 md:flex">
      <Link href="/" className="mb-8 rounded-lg px-2 py-1 focus-visible:outline-2 focus-visible:outline-brand" title="How it works">
        <Logo tone="dark" />
      </Link>
      {GROUPS.map((g) => (
        <div key={g.label} className="mb-6">
          <div className="px-2.5 pb-2 text-[11px] font-semibold tracking-[0.08em] text-nav-ink/70 uppercase">{g.label}</div>
          <ul className="flex flex-col gap-0.5">
            {g.items.map(({ href, label, icon: Icon }) => {
              const active = isActive(path, href);
              return (
                <li key={href}>
                  <Link
                    href={href}
                    aria-current={active ? "page" : undefined}
                    className={cx(
                      "relative flex items-center gap-3 rounded-lg px-2.5 py-2 text-sm transition-colors",
                      "focus-visible:outline-2 focus-visible:outline-brand",
                      active ? "bg-white/10 font-medium text-white" : "text-nav-ink hover:bg-white/5 hover:text-white",
                    )}
                  >
                    {active && <span aria-hidden className="absolute top-2 bottom-2 -left-3 w-1 rounded-r bg-brand" />}
                    <Icon className={cx("size-4", active && "text-[#a99bff]")} aria-hidden />
                    {label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      <div className="mt-auto rounded-xl bg-nav-2 p-3">
        <Link href="/#how" className="flex items-center gap-2 text-sm font-medium text-white hover:underline">
          <CircleQuestionMark className="size-4 text-[#a99bff]" aria-hidden />
          How it works
        </Link>
        <p className="mt-1 text-xs leading-relaxed text-nav-ink">Phase 1 pilot: test videos and test cameras.</p>
      </div>
    </nav>
  );
}

function PhoneNav() {
  const path = usePathname();
  return (
    <nav aria-label="Main" className="border-t border-hairline md:hidden">
      <ul className="flex gap-1 overflow-x-auto px-3 py-1.5">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = isActive(path, href);
          return (
            <li key={href} className="shrink-0">
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={cx(
                  "flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm whitespace-nowrap",
                  active ? "bg-brand-soft font-medium text-brand" : "text-ink-2",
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

const PILL = "inline-flex min-w-0 items-center gap-2 rounded-full border border-hairline bg-surface px-3 py-1.5 shadow-card";

function TopBar() {
  const { link, status } = useLive();
  const router = useRouter();
  const w = status?.worker;
  const s = status?.session;
  const email = getEmail();
  const details = w?.connected
    ? [w.worker_id, w.device, w.fps != null && s ? `${w.fps.toFixed(1)} fps` : null].filter(Boolean).join(" · ")
    : "";
  return (
    <header className="sticky top-0 z-10 border-b border-hairline bg-surface/90 backdrop-blur">
      <div className="flex h-16 items-center gap-3 px-4 text-sm md:px-8">
        <Link href="/" className="md:hidden" title="How it works">
          <LogoMark size={28} />
          <span className="sr-only">Office Activity Tracker</span>
        </Link>
        <div className={PILL}>
          <span
            aria-hidden
            className={cx("size-2 shrink-0 rounded-full ring-4", w?.connected ? "bg-good ring-good/15" : "bg-critical ring-critical/15")}
          />
          <span className="font-medium whitespace-nowrap">
            {w?.connected ? "Worker connected" : status ? "Worker not connected" : "Connecting…"}
          </span>
          {details && <span className="hidden truncate border-l border-hairline pl-2 text-ink-2 sm:inline">{details}</span>}
        </div>
        {s && (
          <div className={cx(PILL, "max-md:hidden")}>
            <span className="relative flex size-2 shrink-0">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-good opacity-60 motion-reduce:hidden" />
              <span className="relative inline-flex size-2 rounded-full bg-good" />
            </span>
            <span className="truncate">
              {s.status === "starting" ? "Starting" : "Tracking"} <span className="font-medium">{s.camera_name}</span>
            </span>
          </div>
        )}
        <div className="ml-auto flex items-center gap-2">
          {link === "closed" && (
            <span className="inline-flex items-center gap-1.5 text-ink-2" title="Live link lost, reconnecting…">
              <WifiOff className="size-4 shrink-0 text-warning" aria-hidden />
              <span className="sr-only sm:not-sr-only">Live link lost, reconnecting…</span>
            </span>
          )}
          {email && (
            <span className="hidden items-center gap-2 lg:inline-flex">
              <span aria-hidden className="flex size-8 items-center justify-center rounded-full bg-brand-soft text-xs font-semibold text-brand">
                {email[0].toUpperCase()}
              </span>
              <span className="text-ink-2">{email}</span>
            </span>
          )}
          <button
            type="button"
            onClick={() => {
              clearSession();
              router.replace("/login/");
            }}
            className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 whitespace-nowrap text-ink-2 hover:bg-wash hover:text-ink focus-visible:outline-2 focus-visible:outline-brand"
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
