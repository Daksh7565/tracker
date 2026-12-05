"use client";

import { ChartColumn } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import useSWR from "swr";

import { Avatar } from "@/components/Avatar";
import { DateNav } from "@/components/DateNav";
import { SegmentBar } from "@/components/SegmentBar";
import { Sparkline, type SparkPoint } from "@/components/Sparkline";
import {
  Card,
  CardHeader,
  type Delta,
  Empty,
  ErrorNote,
  Loading,
  PageTitle,
  Skeleton,
  StatTile,
  StateLegend,
  TimeCell,
  cx,
} from "@/components/ui";
import { fmtDuration, fmtPct } from "@/lib/format";
import { STATE_COLOR, STATE_LABEL, STATES, totalTracked } from "@/lib/states";
import type { DailyOut, OverviewOut, Totals } from "@/lib/types";
import { useDay } from "@/lib/useDay";

const BRAND = "#5b45e0";
const TREND_DAYS = 7;

export default function OverviewPage() {
  const { tz, today, day, isToday, setDay } = useDay();
  const q = `tz=${encodeURIComponent(tz)}&date=${day}`;
  const refresh = { refreshInterval: isToday ? 10_000 : 0 };
  const { data, error, isLoading } = useSWR<OverviewOut>(`/api/overview?${q}`, refresh);
  const daily = useSWR<DailyOut>(`/api/overview/daily?${q}&days=${TREND_DAYS}`, refresh);
  const t = data?.totals;
  const days = daily.data?.days;
  // A day with nothing tracked had 0:00 of each state, but no active share at all (not 0%).
  const points = (pick: (t: Totals) => number | null): SparkPoint[] =>
    (days ?? []).map((d) => ({ date: d.date, value: pick(d.totals) }));
  const trendsLoading = !days && !daily.error; // the day's figures can come first; the trends follow
  const trend = (draw: () => ReactNode) => (days ? draw() : trendsLoading ? <Skeleton className="h-10 w-[104px] shrink-0" /> : null);

  return (
    <>
      <PageTitle
        title="Overview"
        sub="Everyone's time for the day, the last 7 days' trend, and people ranked by active share."
        right={<DateNav day={day} today={today} onChange={setDay} />}
      />
      <ErrorNote error={error ?? daily.error} className="mb-4" />
      {isLoading && !data && <OverviewSkeleton />}
      {data && t && (
        <div className={cx("space-y-6", isLoading && "opacity-60")}>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5" role={trendsLoading ? "status" : undefined}>
            {trendsLoading && <span className="sr-only">Loading…</span>}
            <StatTile
              label="Active share, everyone"
              value={fmtPct(t.active_pct)}
              hint={`${fmtDuration(t.active_seconds)} working of ${fmtDuration(totalTracked(t))} tracked`}
              delta={days ? activeDelta(days) : null}
              trend={trend(() => (
                <Sparkline points={points((x) => x.active_pct)} label="Active share" accent={BRAND} format={fmtPct} max={100} />
              ))}
              className="sm:col-span-2 xl:col-span-1"
            />
            {STATES.map((s) => (
              <StatTile
                key={s}
                label={STATE_LABEL[s]}
                value={fmtDuration(t[s])}
                dot={STATE_COLOR[s]}
                trend={trend(() => (
                  <Sparkline points={points((x) => x[s])} label={STATE_LABEL[s]} accent={STATE_COLOR[s]} format={fmtDuration} />
                ))}
              />
            ))}
          </div>

          <Card className="overflow-hidden">
            <CardHeader
              title="People by active share"
              sub="Active share = working ÷ (working + on phone + idle + away). Away counts up to 30 minutes per absence."
              right={<StateLegend />}
            />
            {data.people.length === 0 && totalTracked(data.unidentified) === 0 ? (
              <Empty icon={ChartColumn} title={isToday ? "No time tracked yet today" : "No time tracked this day"}>
                Start a camera on the Live page and the day fills in here.
              </Empty>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-sm">
                  <thead>
                    <tr className="border-y border-hairline bg-page text-left text-xs text-ink-2">
                      <th className="py-2.5 pl-5 font-medium">Person</th>
                      <th className="py-2.5 pr-4 text-right font-medium">Active</th>
                      <th className="w-[28%] py-2.5 pr-6 font-medium">Split</th>
                      {STATES.map((s) => (
                        <th key={s} className="py-2.5 pr-5 text-right font-medium">
                          {STATE_LABEL[s]}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-hairline">
                    {data.people.map((p) => (
                      <tr key={p.id} className="transition-colors hover:bg-page">
                        <td className="py-3 pl-5">
                          <Link href={`/person/?id=${p.id}&date=${day}`} className="flex items-center gap-2.5 font-medium hover:text-brand">
                            <Avatar personId={p.id} label={p.label} size={30} />
                            {p.label}
                          </Link>
                        </td>
                        <td className="py-3 pr-4 text-right font-semibold tabular">{fmtPct(p.totals.active_pct)}</td>
                        <td className="py-3 pr-6">
                          <SegmentBar totals={p.totals} />
                        </td>
                        {STATES.map((s) => (
                          <td key={s} className="py-3 pr-5 text-right">
                            <TimeCell seconds={p.totals[s]} />
                          </td>
                        ))}
                      </tr>
                    ))}
                    {totalTracked(data.unidentified) > 0 && (
                      <tr className="text-ink-2">
                        <td className="py-3 pl-5">
                          <span className="flex items-center gap-2.5">
                            <span className="flex size-[30px] items-center justify-center rounded-full border border-dashed border-hairline">?</span>
                            Unidentified
                          </span>
                        </td>
                        <td className="py-3 pr-4 text-right tabular">{fmtPct(data.unidentified.active_pct)}</td>
                        <td className="py-3 pr-6">
                          <SegmentBar totals={data.unidentified} />
                        </td>
                        {STATES.map((s) => (
                          <td key={s} className="py-3 pr-5 text-right">
                            <TimeCell seconds={data.unidentified[s]} />
                          </td>
                        ))}
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}
    </>
  );
}

/** The day's active share against the average of the earlier days that had any tracking. */
function activeDelta(days: DailyOut["days"]): Delta | null {
  const cur = days.at(-1)?.totals.active_pct;
  const earlier = days
    .slice(0, -1)
    .map((d) => d.totals.active_pct)
    .filter((v): v is number => v != null);
  if (cur == null || earlier.length === 0) return null;
  const diff = Math.round(cur - earlier.reduce((a, b) => a + b, 0) / earlier.length);
  return {
    text: `${diff > 0 ? "+" : diff < 0 ? "−" : "±"}${Math.abs(diff)} pts`,
    dir: diff > 0 ? "up" : diff < 0 ? "down" : "flat",
    good: diff > 0 ? true : diff < 0 ? false : null,
    vs: `vs ${earlier.length === 1 ? "the day before" : `the ${earlier.length} earlier days' average`}`,
  };
}

function OverviewSkeleton() {
  return (
    <Loading className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {[0, 1, 2, 3, 4].map((i) => (
          <div key={i} className={cx("rounded-xl border border-hairline bg-surface p-4", i === 0 && "sm:col-span-2 xl:col-span-1")}>
            <Skeleton className="h-4 w-24" />
            <div className="mt-3 flex items-end justify-between">
              <Skeleton className="h-7 w-20" />
              <Skeleton className="h-9 w-24" />
            </div>
          </div>
        ))}
      </div>
      <div className="rounded-xl border border-hairline bg-surface p-5">
        <Skeleton className="h-5 w-48" />
        <div className="mt-6 space-y-4">
          {[0, 1, 2].map((i) => (
            <div key={i} className="flex items-center gap-4">
              <Skeleton className="size-8 rounded-full" />
              <Skeleton className="h-4 w-28" />
              <Skeleton className="h-2 flex-1 rounded-full" />
              <Skeleton className="h-4 w-40" />
            </div>
          ))}
        </div>
      </div>
    </Loading>
  );
}
