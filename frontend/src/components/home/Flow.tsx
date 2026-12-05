"use client";

import { ChevronLeft, ChevronRight, Cpu, Database, LayoutDashboard, ListChecks, MapPin, Pause, Play, Video } from "lucide-react";
import { type CSSProperties, useEffect, useState, useSyncExternalStore } from "react";

import { cx } from "@/components/ui";

const STEP_MS = 3200;

const STEPS = [
  {
    icon: Video,
    title: "Camera",
    short: "A video file, a webcam or OBS",
    detail:
      "One camera is tracked at a time. In this pilot it is a test video, or a camera plugged into the worker's computer: the laptop webcam, a phone camera app, or OBS. Office cameras come only after the people in view have agreed.",
    where: "The worker's computer, or its video folder",
  },
  {
    icon: Cpu,
    title: "AI worker",
    short: "Finds people, poses and phones",
    detail:
      "Several times a second, AI models find each person's body pose and spot phones, laptops, keyboards and monitors. A tracker follows each person from frame to frame, and a face check recognises them again when they come back, even on another day.",
    where: "A Colab GPU, or the laptop",
  },
  {
    icon: ListChecks,
    title: "Activity rules",
    short: "Working, phone, idle or away",
    detail:
      "Where the hands, face and phone are gives each person one of four states. A new state counts only once it has held for a few seconds, so one bad frame can't flip it, and the time is dated back to when it really began.",
    where: "Inside the worker",
  },
  {
    icon: Database,
    title: "Backend",
    short: "Saves time, never video",
    detail:
      "Time is saved as segments: who, which state, from when to when. No video is stored. While someone watches, the backend passes the live view on to their browser.",
    where: "A small server and its database",
  },
  {
    icon: LayoutDashboard,
    title: "Dashboard",
    short: "Live view and daily totals",
    detail:
      "See who is in view right now, each person's day as a timeline, and today's totals for everyone. Cameras are started, stopped and switched from here.",
    where: "Any browser, after logging in",
  },
] as const;

const LAST = STEPS.length - 1;

function subscribe(cb: () => void) {
  const m = window.matchMedia("(prefers-reduced-motion: reduce)");
  m.addEventListener("change", cb);
  return () => m.removeEventListener("change", cb);
}

/** True when the visitor asked for less motion; also on the server, so the static page starts still. */
function useReducedMotion(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    () => true,
  );
}

/** The five steps from camera to dashboard. They light up in turn, and a dot runs along the line to the
 *  next one; clicking a step stops that and shows it. Still for visitors who turned motion off. */
export function Flow() {
  const reduced = useReducedMotion();
  const [active, setActive] = useState(0);
  const [paused, setPaused] = useState<boolean | null>(null); // null: the visitor hasn't chosen
  const playing = !(paused ?? reduced);

  useEffect(() => {
    if (!playing) return;
    const id = setTimeout(() => setActive((a) => (a === LAST ? 0 : a + 1)), STEP_MS);
    return () => clearTimeout(id);
  }, [active, playing]);

  const pick = (i: number) => {
    setActive((i + STEPS.length) % STEPS.length);
    setPaused(true);
  };
  const step = STEPS[active];
  const StepIcon = step.icon;

  return (
    <div>
      <div className="relative">
        <div aria-hidden className="absolute top-[31px] hidden h-0.5 bg-hairline md:block" style={{ left: "calc(10% - 9.6px)", right: "calc(10% - 9.6px)" }}>
          <div className="absolute inset-y-0 left-0 bg-brand transition-[width] duration-500" style={{ width: `${(active / LAST) * 100}%` }} />
          {playing && active < LAST && (
            <div className="absolute inset-y-0" style={{ left: `${(active / LAST) * 100}%`, width: `${100 / LAST}%` }}>
              <div
                key={active}
                className="relative h-full animate-flow bg-gradient-to-r from-brand to-[#a99bff]"
                style={{ "--flow-step": `${STEP_MS}ms` } as CSSProperties}
              >
                <span className="absolute -top-[5px] -right-1.5 size-3 rounded-full bg-brand shadow-[0_0_0_5px_rgba(91,69,224,0.18)]" />
              </div>
            </div>
          )}
        </div>
        <ol className="relative grid gap-2 md:grid-cols-5 md:gap-6">
          {STEPS.map((s, i) => {
            const Icon = s.icon;
            const isActive = i === active;
            const done = i < active;
            return (
              <li key={s.title}>
                <button
                  type="button"
                  onClick={() => pick(i)}
                  aria-current={isActive ? "step" : undefined}
                  aria-controls="flow-detail"
                  className={cx(
                    "group flex w-full items-start gap-4 rounded-xl p-2 text-left md:flex-col md:items-center md:gap-0 md:text-center",
                    "focus-visible:outline-2 focus-visible:outline-brand",
                  )}
                >
                  <span
                    className={cx(
                      "relative z-10 flex size-12 shrink-0 items-center justify-center rounded-full border transition-all duration-300",
                      isActive && "border-brand bg-brand text-white ring-8 ring-brand/15",
                      done && "border-brand/30 bg-brand-soft text-brand",
                      !isActive && !done && "border-hairline bg-surface text-ink-2 group-hover:border-brand/40 group-hover:text-brand",
                    )}
                  >
                    <Icon className="size-5" aria-hidden />
                  </span>
                  <span className="md:mt-4">
                    <span className="block text-xs font-semibold text-brand">Step {i + 1}</span>
                    <span className="mt-0.5 block font-semibold">{s.title}</span>
                    <span className="mt-1 block text-sm text-ink-2">{s.short}</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      </div>

      <div
        id="flow-detail"
        className="mt-8 grid gap-5 rounded-2xl border border-hairline bg-surface p-6 shadow-card md:mt-10 md:grid-cols-[auto_minmax(0,1fr)_auto] md:items-start md:p-8"
      >
        <span className="flex size-14 items-center justify-center rounded-2xl bg-brand-soft text-brand">
          <StepIcon className="size-6" aria-hidden />
        </span>
        <div>
          <p className="text-xs font-semibold text-brand">
            Step {active + 1} of {STEPS.length}
          </p>
          <h3 className="mt-1 text-xl font-semibold tracking-tight">{step.title}</h3>
          <p className="mt-2 max-w-2xl leading-relaxed text-ink-2">{step.detail}</p>
          <p className="mt-4 inline-flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg bg-wash px-3 py-1.5 text-sm">
            <MapPin className="size-4 text-ink-2" aria-hidden />
            <span className="text-ink-2">Runs on</span>
            <span className="font-medium">{step.where}</span>
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          <IconButton label="Previous step" onClick={() => pick(active - 1)}>
            <ChevronLeft className="size-4" aria-hidden />
          </IconButton>
          <IconButton label={playing ? "Pause the animation" : "Play the animation"} onClick={() => setPaused(playing)}>
            {playing ? <Pause className="size-4" aria-hidden /> : <Play className="size-4" aria-hidden />}
          </IconButton>
          <IconButton label="Next step" onClick={() => pick(active + 1)}>
            <ChevronRight className="size-4" aria-hidden />
          </IconButton>
        </div>
      </div>
    </div>
  );
}

function IconButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className="flex size-9 items-center justify-center rounded-lg border border-hairline bg-surface text-ink-2 shadow-card hover:bg-wash hover:text-ink focus-visible:outline-2 focus-visible:outline-brand"
    >
      {children}
    </button>
  );
}
