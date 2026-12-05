"use client";

import { AlertCircle, Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";

import { fmtDuration } from "@/lib/format";
import { STATE_COLOR, STATE_LABEL, STATES } from "@/lib/states";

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
        "inline-flex items-center justify-center gap-1.5 rounded-md font-medium transition-colors",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
        "disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-8 px-3 text-sm" : "h-9 px-4 text-sm",
        variant === "primary" && "bg-ink text-white hover:bg-black",
        variant === "secondary" && "border border-hairline bg-surface text-ink hover:bg-wash",
        variant === "ghost" && "text-ink-2 hover:bg-wash hover:text-ink",
        variant === "danger" && "border border-hairline bg-surface text-critical hover:bg-wash",
        className,
      )}
    >
      {busy && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return <section className={cx("rounded-lg border border-hairline bg-surface", className)}>{children}</section>;
}

export function CardHeader({ title, sub, right }: { title: ReactNode; sub?: ReactNode; right?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 px-5 pt-4 pb-3">
      <div>
        <h2 className="text-base font-semibold">{title}</h2>
        {sub && <p className="mt-0.5 text-sm text-ink-2">{sub}</p>}
      </div>
      {right}
    </div>
  );
}

export function PageTitle({ title, sub, right }: { title: string; sub?: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {sub && <p className="mt-1 text-sm text-ink-2">{sub}</p>}
      </div>
      {right}
    </div>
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

export function ErrorNote({ error, className }: { error: unknown; className?: string }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div
      role="alert"
      className={cx("flex items-start gap-2 rounded-md border border-hairline bg-surface px-3 py-2 text-sm", className)}
    >
      <AlertCircle className="mt-0.5 size-4 shrink-0 text-critical" aria-hidden />
      <span>{message}</span>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="mt-1 max-w-md text-sm text-ink-2">{children}</div>}
    </div>
  );
}

/** Label + value; the value in the system sans, proportional figures. */
export function StatTile({ label, value, dot, hint }: { label: string; value: string; dot?: string; hint?: string }) {
  return (
    <div className="rounded-lg border border-hairline bg-surface px-4 py-3">
      <div className="flex items-center gap-1.5 text-sm text-ink-2">
        {dot && <span aria-hidden className="size-2.5 rounded-full" style={{ background: dot }} />}
        {label}
      </div>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-ink-2">{hint}</div>}
    </div>
  );
}

export function TimeCell({ seconds }: { seconds: number }) {
  return <span className={cx("tabular", seconds === 0 && "text-ink-2")}>{fmtDuration(seconds)}</span>;
}
