"use client";

import { useState } from "react";

import { dayStart, fmtDuration, fmtTime, shiftDay, tzOffsetMs } from "@/lib/format";
import { STATE_COLOR, STATE_LABEL } from "@/lib/states";
import type { TimelineSegment } from "@/lib/types";

import { Button, StateLegend, cx } from "./ui";

const MIN = 60_000;
const STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 180, 360].map((m) => m * MIN);

type Seg = TimelineSegment & { a: number; b: number };

/**
 * The day as coloured bars over a time axis: one block per stretch of a state, 2px surface gap between
 * blocks. Zooms to the hours with activity unless "Whole day" is chosen. Hover or focus a block for its
 * times; the same rows are in the table view.
 */
export function Timeline({ segments, day, tz, now }: { segments: TimelineSegment[]; day: string; tz: string; now: number }) {
  const [whole, setWhole] = useState(false);
  const [table, setTable] = useState(false);
  const [hover, setHover] = useState<Seg | null>(null);

  const segs: Seg[] = segments.map((s) => ({ ...s, a: Date.parse(s.start), b: Date.parse(s.end) }));
  const dayLo = dayStart(day, tz);
  const dayHi = dayStart(shiftDay(day, 1), tz);
  let lo = dayLo;
  let hi = dayHi;
  if (!whole && segs.length) {
    const first = Math.min(...segs.map((s) => s.a));
    const last = Math.max(...segs.map((s) => s.b));
    const pad = Math.max((last - first) * 0.05, MIN);
    const step = pickStep(last - first + 2 * pad, 6);
    const off = tzOffsetMs(first, tz);
    lo = Math.max(dayLo, Math.floor((first - pad + off) / step) * step - off);
    hi = Math.min(dayHi, Math.ceil((last + pad + off) / step) * step - off);
  }
  const span = hi - lo;
  const step = pickStep(span, 8);
  const off = tzOffsetMs(lo, tz);
  const ticks: number[] = [];
  for (let t = Math.ceil((lo + off) / step) * step - off; t <= hi; t += step) ticks.push(t);
  const pos = (t: number) => ((Math.min(Math.max(t, lo), hi) - lo) / span) * 100;
  const showNow = segs.some((s) => s.open) && now >= lo && now <= hi;

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <StateLegend />
        <div className="flex gap-1.5">
          <Button size="sm" variant={whole ? "ghost" : "secondary"} onClick={() => setWhole(false)} aria-pressed={!whole} disabled={!segs.length}>
            Active hours
          </Button>
          <Button size="sm" variant={whole ? "secondary" : "ghost"} onClick={() => setWhole(true)} aria-pressed={whole}>
            Whole day
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setTable(!table)} aria-pressed={table}>
            {table ? "Hide table" : "Show as table"}
          </Button>
        </div>
      </div>

      <div className="relative pt-12">
        {hover && (
          <div
            className="pointer-events-none absolute top-0 z-10 -translate-x-1/2 rounded-md border border-hairline bg-surface px-3 py-1.5 text-xs whitespace-nowrap shadow-sm"
            style={{ left: `${Math.min(92, Math.max(8, (pos(hover.a) + pos(hover.b)) / 2))}%` }}
          >
            <SegText s={hover} tz={tz} />
          </div>
        )}
        <div className="relative h-7 rounded-md bg-wash" role="list" aria-label="Timeline">
          {ticks.map((t) => (
            <div key={t} aria-hidden className="absolute inset-y-0 w-px bg-surface" style={{ left: `${pos(t)}%` }} />
          ))}
          {segs.map((s, i) => {
            const x = pos(s.a);
            const w = pos(s.b) - x;
            if (w <= 0) return null;
            return (
              <div
                key={i}
                role="listitem"
                tabIndex={0}
                aria-label={`${STATE_LABEL[s.state] ?? s.state} ${fmtTime(s.a, tz)} to ${s.open ? "now" : fmtTime(s.b, tz)}, ${fmtDuration((s.b - s.a) / 1000)}`}
                onMouseEnter={() => setHover(s)}
                onMouseLeave={() => setHover(null)}
                onFocus={() => setHover(s)}
                onBlur={() => setHover(null)}
                className="absolute inset-y-0 rounded-[3px] outline-none focus-visible:ring-2 focus-visible:ring-ink"
                style={{
                  left: `calc(${x}% + 1px)`,
                  width: `max(calc(${w}% - 2px), 2px)`,
                  background: STATE_COLOR[s.state] ?? "#c2c2c2",
                }}
              />
            );
          })}
          {showNow && (
            <div aria-hidden className="absolute -inset-y-1 w-0.5 rounded bg-ink" style={{ left: `${pos(now)}%` }} title="Now" />
          )}
        </div>
        <div className="relative mt-1.5 h-4 text-xs text-ink-2 tabular" aria-hidden>
          {ticks.map((t, i) => (
            <span
              key={t}
              className={cx("absolute", i === 0 && pos(t) < 3 ? "" : "-translate-x-1/2")}
              style={{ left: `${pos(t)}%` }}
            >
              {fmtTime(t, tz)}
            </span>
          ))}
        </div>
      </div>
      {segs.length === 0 && <p className="mt-4 text-sm text-ink-2">No time tracked this day.</p>}

      {table && segs.length > 0 && (
        <table className="mt-5 w-full text-sm">
          <thead>
            <tr className="border-b border-hairline text-left text-xs text-ink-2">
              <th className="py-1.5 font-medium">State</th>
              <th className="py-1.5 font-medium">From</th>
              <th className="py-1.5 font-medium">To</th>
              <th className="py-1.5 text-right font-medium">Time</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-hairline tabular">
            {segs.map((s, i) => (
              <tr key={i}>
                <td className="py-1.5">{STATE_LABEL[s.state] ?? s.state}</td>
                <td className="py-1.5">{fmtTime(s.a, tz, true)}</td>
                <td className="py-1.5">{s.open ? "now" : fmtTime(s.b, tz, true)}</td>
                <td className="py-1.5 text-right">
                  {fmtDuration((s.b - s.a) / 1000)}
                  {s.capped && <span className="text-ink-2"> (capped)</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function SegText({ s, tz }: { s: Seg; tz: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <span aria-hidden className="size-2 rounded-full" style={{ background: STATE_COLOR[s.state] }} />
      <span className="font-medium">{STATE_LABEL[s.state] ?? s.state}</span>
      <span className="text-ink-2 tabular">
        {fmtTime(s.a, tz, true)}–{s.open ? "now" : fmtTime(s.b, tz, true)} · {fmtDuration((s.b - s.a) / 1000)}
      </span>
      {s.capped && <span className="text-ink-2">· counted up to the 30 min limit</span>}
    </span>
  );
}

function pickStep(span: number, maxTicks: number): number {
  return STEPS.find((s) => span / s <= maxTicks) ?? STEPS[STEPS.length - 1];
}
