"use client";

import { fmtDuration, fmtPct } from "@/lib/format";
import { STATE_COLOR, STATE_LABEL, STATES, totalTracked } from "@/lib/states";
import type { Totals } from "@/lib/types";

import { cx } from "./ui";

/**
 * One whole split into its parts: the share of the tracked time in each state.
 * Thin figure (8px, rounded ends, no text) with a 2px surface gap between parts. The numbers are always
 * printed beside it, and the accessible name and hover text give every part.
 */
export function SegmentBar({ totals, className, delay }: { totals: Totals; className?: string; delay?: number }) {
  const total = totalTracked(totals);
  const parts = STATES.filter((s) => totals[s] > 0);
  const name =
    total > 0
      ? parts.map((s) => `${STATE_LABEL[s]} ${fmtDuration(totals[s])} (${fmtPct((100 * totals[s]) / total)})`).join(", ")
      : "No tracked time";
  return (
    <div role="img" aria-label={name} title={name} className={className}>
      {/* Grows in from the left when it appears (not when motion is turned off). */}
      <div
        className={cx("flex h-2 w-full origin-left gap-[2px] rounded-full bg-wash", delay !== undefined && "motion-safe:animate-grow-x")}
        style={delay !== undefined ? { animationDelay: `${delay}ms` } : undefined}
      >
        {parts.map((s) => (
          <div
            key={s}
            className="h-full first:rounded-l-full last:rounded-r-full"
            style={{ flex: `${totals[s]} 1 0`, background: STATE_COLOR[s], minWidth: 2 }}
          />
        ))}
      </div>
    </div>
  );
}
