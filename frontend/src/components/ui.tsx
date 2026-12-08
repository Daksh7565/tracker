"use client";

import { AlertCircle, ArrowDownRight, ArrowUpRight, Loader2, type LucideIcon, Minus } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";

import { fmtDuration } from "@/lib/format";
import { STATE_COLOR, STATE_LABEL, STATE_SOFT, STATES } from "@/lib/states";

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md";
  busy?: boolean;
};

export function Button({ variant = "secondary", size = "md", busy, className, children, disabled, ...rest }: ButtonProps) {
  return (
    <button
      {...rest}
      disabled={disabled || busy}
      className={cx(
        "inline-flex items-center justify-center gap-1.5 rounded-lg font-medium whitespace-nowrap transition-colors",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
        "disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-8 px-3 text-sm" : "h-9 px-4 text-sm",
        variant === "primary" && "bg-brand text-white shadow-card hover:bg-brand-hover",
        variant === "secondary" && "border border-hairline bg-surface text-ink shadow-card hover:bg-wash",
        variant === "ghost" && "text-ink-2 hover:bg-wash hover:text-ink",
        variant === "danger" && "border border-critical/25 bg-surface text-critical shadow-card hover:bg-critical/5",
        className,
      )}
    >
      {busy && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return <section className={cx("rounded-xl border border-hairline bg-surface shadow-card", className)}>{children}</section>;
}

export function CardHeader({ title, sub, right }: { title: ReactNode; sub?: ReactNode; right?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 px-5 pt-4 pb-3">
      <div className="min-w-0">
        <h2 className="text-[15px] font-semibold">{title}</h2>
        {sub && <p className="mt-0.5 text-sm text-ink-2">{sub}</p>}
      </div>
      {right}
    </div>
  );
}

export function PageTitle({ title, sub, right }: { title: string; sub?: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-[26px] leading-tight font-semibold tracking-tight">{title}</h1>
        {sub && <p className="mt-1.5 text-sm text-ink-2">{sub}</p>}
      </div>
      {right}
    </div>
  );
}

/** A small rounded label: a status, a type, a count. The dot (if any) carries the colour; text stays ink. */
export function Pill({ children, dot, tone = "neutral", className }: { children: ReactNode; dot?: string; tone?: "neutral" | "brand" | "good"; className?: string }) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        tone === "neutral" && "bg-wash text-ink-2",
        tone === "brand" && "bg-brand-soft text-brand",
        tone === "good" && "bg-good/10 text-good-text",
        className,
      )}
    >
      {dot && <span aria-hidden className="size-1.5 rounded-full" style={{ background: dot }} />}
      {children}
    </span>
  );
}

/** A coloured dot beside the state's name. The dot carries the colour; the text stays in ink. */
export function StateBadge({ state, since, className }: { state: string | null; since?: string; className?: string }) {
  const color = state ? STATE_COLOR[state] : undefined;
  return (
    <span className={cx("inline-flex items-center gap-1.5 text-sm whitespace-nowrap", className)}>
      <span
        aria-hidden
        className="size-2.5 shrink-0 rounded-full"
        style={color ? { background: color } : { boxShadow: "inset 0 0 0 1.5px #9c9c9c" }}
      />
      <span>{state ? (STATE_LABEL[state] ?? state) : "Settling…"}</span>
      {since && <span className="text-ink-2 tabular">{since}</span>}
    </span>
  );
}

/** The state as a tinted chip: soft background in the state's hue, a dot, the name in ink. */
export function StateChip({ state, since, className }: { state: string | null; since?: string; className?: string }) {
  const color = state ? STATE_COLOR[state] : undefined;
  return (
    <span
      className={cx("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium whitespace-nowrap", className)}
      style={{ background: state ? STATE_SOFT[state] : "#f1f3f6" }}
    >
      <span
        aria-hidden
        className="size-2 shrink-0 rounded-full"
        style={color ? { background: color } : { boxShadow: "inset 0 0 0 1.5px #9c9c9c" }}
      />
      <span>{state ? (STATE_LABEL[state] ?? state) : "Settling…"}</span>
      {since && <span className="font-normal text-ink-2 tabular">{since}</span>}
    </span>
  );
}

export function StateLegend({ className }: { className?: string }) {
  return (
    <ul className={cx("flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-2", className)} aria-label="Legend">
      {STATES.map((s) => (
        <li key={s} className="inline-flex items-center gap-1.5">
          <span aria-hidden className="size-2.5 rounded-full" style={{ background: STATE_COLOR[s] }} />
          {STATE_LABEL[s]}
        </li>
      ))}
    </ul>
  );
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-10 text-sm text-ink-2" role="status">
      <Loader2 className="size-4 animate-spin" aria-hidden />
      {label}
    </div>
  );
}

/** A grey shape where content is about to appear. */
export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cx("animate-pulse rounded-md bg-[#e9ecf1] motion-reduce:animate-none", className)} />;
}

/** Wraps a page's placeholder shapes; screen readers (and the tests) hear "Loading…". */
export function Loading({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div role="status" className={className}>
      <span className="sr-only">Loading…</span>
      {children}
    </div>
  );
}

export function ErrorNote({ error, className }: { error: unknown; className?: string }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div
      role="alert"
      className={cx("flex items-start gap-2 rounded-lg border border-critical/20 bg-critical/5 px-3 py-2 text-sm", className)}
    >
      <AlertCircle className="mt-0.5 size-4 shrink-0 text-critical" aria-hidden />
      <span>{message}</span>
    </div>
  );
}

export function Empty({ title, icon: Icon, children }: { title: string; icon?: LucideIcon; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      {Icon && (
        <span className="mb-3 flex size-11 items-center justify-center rounded-full bg-wash text-ink-2">
          <Icon className="size-5" aria-hidden />
        </span>
      )}
      <p className="font-medium">{title}</p>
      {children && <div className="mt-1 max-w-md text-sm text-ink-2">{children}</div>}
    </div>
  );
}

export type Delta = { text: string; dir: "up" | "down" | "flat"; good: boolean | null; vs: string };

/**
 * The stat tile (dataviz figure contract): label, value, an optional change against a named period, and an
 * optional trend. The change's colour says good or bad (up is good for working, bad for the others), and an
 * arrow says the direction, so colour never stands alone.
 */
export function StatTile({
  label,
  value,
  dot,
  hint,
  delta,
  trend,
  className,
}: {
  label: string;
  value: string;
  dot?: string;
  hint?: string;
  delta?: Delta | null;
  trend?: ReactNode;
  className?: string;
}) {
  const Arrow = delta?.dir === "up" ? ArrowUpRight : delta?.dir === "down" ? ArrowDownRight : Minus;
  return (
    <div className={cx("rounded-xl border border-hairline bg-surface p-4 shadow-card", className)}>
      <div className="flex items-center gap-1.5 text-sm text-ink-2">
        {dot && <span aria-hidden className="size-2.5 rounded-full" style={{ background: dot }} />}
        {label}
      </div>
      <div className="mt-1.5 flex items-end justify-between gap-3">
        <div className="min-w-0 text-[26px] leading-none font-semibold tracking-tight tabular">{value}</div>
        {trend}
      </div>
      {delta && (
        <div className="mt-2.5 flex flex-wrap items-center gap-x-1.5 text-xs">
          <span
            className={cx(
              "inline-flex items-center gap-0.5 font-medium",
              delta.good === true && "text-good-text",
              delta.good === false && "text-critical",
              delta.good === null && "text-ink-2",
            )}
          >
            <Arrow className="size-3.5" aria-hidden />
            {delta.text}
          </span>
          <span className="text-ink-2">{delta.vs}</span>
        </div>
      )}
      {hint && <div className={cx("text-xs text-ink-2", delta ? "mt-1" : "mt-2.5")}>{hint}</div>}
    </div>
  );
}

export function TimeCell({ seconds }: { seconds: number }) {
  return <span className={cx("tabular", seconds === 0 && "text-ink-2")}>{fmtDuration(seconds)}</span>;
}
