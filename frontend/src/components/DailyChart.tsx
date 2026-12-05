"use client";

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { fmtDay, fmtDuration, fmtPct } from "@/lib/format";
import { STATE_COLOR, STATE_LABEL, STATES, type TrackedState, totalTracked } from "@/lib/states";
import type { Totals } from "@/lib/types";

import { Button, StateLegend, TimeCell } from "./ui";

type Row = { date: string; label: string; totals: Totals } & Record<TrackedState, number>;

/**
 * Time per state for each day, as stacked columns (<= 24px, 4px rounded top, square at the baseline,
 * 2px surface gap between the parts). One axis, in minutes or hours. Hover a day for its numbers;
 * the table view has them all.
 */
export function DailyChart({ days }: { days: { date: string; totals: Totals }[] }) {
  const [table, setTable] = useState(false);
  const maxDay = Math.max(0, ...days.map((d) => totalTracked(d.totals)));
  const hours = maxDay >= 2 * 3600;
  const div = hours ? 3600 : 60;
  const rows: Row[] = days.map((d) => ({
    date: d.date,
    label: fmtDay(d.date, { year: undefined, weekday: days.length <= 7 ? "short" : undefined }),
    totals: d.totals,
    working: d.totals.working / div,
    phone: d.totals.phone / div,
    idle: d.totals.idle / div,
    away: d.totals.away / div,
  }));
  const ticks = niceTicks(maxDay / div);

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <StateLegend />
        <Button size="sm" variant="ghost" onClick={() => setTable(!table)} aria-pressed={table}>
          {table ? "Hide table" : "Show as table"}
        </Button>
      </div>
      {maxDay === 0 ? (
        <p className="py-8 text-sm text-ink-2">No time tracked in these days.</p>
      ) : (
        <div className="h-[280px]" role="img" aria-label={`Time per state for each of the ${days.length} days; the table view has the numbers`}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap="25%">
              <CartesianGrid vertical={false} stroke="#e7e7e7" />
              <XAxis
                dataKey="label"
                tickLine={false}
                axisLine={{ stroke: "#c2c2c2" }}
                tick={{ fill: "#666666", fontSize: 12 }}
                interval="preserveStartEnd"
                minTickGap={12}
              />
              <YAxis
                tickLine={false}
                axisLine={false}
                tick={{ fill: "#666666", fontSize: 12 }}
                width={56}
                ticks={ticks}
                domain={[0, ticks[ticks.length - 1]]}
                tickFormatter={(v: number) => `${v} ${hours ? "h" : "min"}`}
              />
              <Tooltip
                cursor={{ fill: "rgba(11,11,11,0.04)" }}
                isAnimationActive={false}
                content={(p) => <DayTip row={(p.payload?.[0]?.payload as Row | undefined) ?? null} />}
              />
              {STATES.map((s) => (
                <Bar
                  key={s}
                  dataKey={s}
                  stackId="day"
                  fill={STATE_COLOR[s]}
                  maxBarSize={24}
                  isAnimationActive={false}
                  shape={(props: unknown) => <Part {...(props as PartProps)} state={s} />}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
      {table && (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[560px] text-sm">
            <thead>
              <tr className="border-b border-hairline text-left text-xs text-ink-2">
                <th className="py-1.5 font-medium">Day</th>
                {STATES.map((s) => (
                  <th key={s} className="py-1.5 text-right font-medium">
                    {STATE_LABEL[s]}
                  </th>
                ))}
                <th className="py-1.5 text-right font-medium">Active</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-hairline">
              {rows.map((r) => (
                <tr key={r.date}>
                  <td className="py-1.5">{fmtDay(r.date)}</td>
                  {STATES.map((s) => (
                    <td key={s} className="py-1.5 text-right">
                      <TimeCell seconds={r.totals[s]} />
                    </td>
                  ))}
                  <td className="py-1.5 text-right tabular">{fmtPct(r.totals.active_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** Whole-number axis steps (1, 2, 5, 10, 15, 20, 30, 60), at most 5 of them, from 0 to just above `max`. */
function niceTicks(max: number): number[] {
  const step = [1, 2, 5, 10, 15, 20, 30, 60].find((s) => max / s <= 5) ?? Math.ceil(max / 5);
  const top = Math.max(step, Math.ceil(max / step) * step);
  return Array.from({ length: top / step + 1 }, (_, i) => i * step);
}

type PartProps ={ x?: number; y?: number; width?: number; height?: number; fill?: string; payload?: Row };

/** One state's part of a day's column: rounded top only if it is the top part, a gap below unless lowest. */
function Part({ x = 0, y = 0, width = 0, height = 0, fill, payload, state }: PartProps & { state: TrackedState }) {
  if (!payload || height <= 0 || width <= 0) return null;
  const present = STATES.filter((s) => payload[s] > 0);
  const isTop = present[present.length - 1] === state;
  const isBottom = present[0] === state;
  const h = isBottom ? height : height - 2;
  if (h <= 0.5) return null;
  const r = isTop ? Math.min(4, h, width / 2) : 0;
  const d = r
    ? `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + width - r} Q${x + width},${y} ${x + width},${y + r} V${y + h} Z`
    : `M${x},${y} H${x + width} V${y + h} H${x} Z`;
  return <path d={d} fill={fill} />;
}

function DayTip({ row }: { row: Row | null }) {
  if (!row) return null;
  const total = totalTracked(row.totals);
  return (
    <div className="rounded-md border border-hairline bg-surface px-3 py-2 text-xs shadow-sm">
      <div className="mb-1 font-medium">{fmtDay(row.date)}</div>
      <table className="tabular">
        <tbody>
          {STATES.map((s) => (
            <tr key={s}>
              <td className="pr-3">
                <span className="inline-flex items-center gap-1.5">
                  <span aria-hidden className="size-2 rounded-full" style={{ background: STATE_COLOR[s] }} />
                  {STATE_LABEL[s]}
                </span>
              </td>
              <td className="text-right">{fmtDuration(row.totals[s])}</td>
            </tr>
          ))}
          <tr className="text-ink-2">
            <td className="pt-1 pr-3">Active</td>
            <td className="pt-1 text-right">
              {fmtPct(row.totals.active_pct)} of {fmtDuration(total)}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}
