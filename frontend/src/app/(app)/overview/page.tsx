"use client";

import { ArrowDown, ArrowDownRight, ArrowUp, ArrowUpRight, ChartColumn, Coffee, DoorOpen, Laptop, Minus, Smartphone, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import useSWR from "swr";

import { Avatar } from "@/components/Avatar";
import { DateNav } from "@/components/DateNav";
import { CountUp, stagger } from "@/components/motion";
import { SegmentBar } from "@/components/SegmentBar";
import { Sparkline, type SparkPoint } from "@/components/Sparkline";
import { Card, CardHeader, type Delta, Empty, ErrorNote, Loading, PageTitle, Skeleton, StateLegend, TimeCell, cx } from "@/components/ui";
import { fmtDuration, fmtPct } from "@/lib/format";
import { STATE_COLOR, STATE_LABEL, STATE_SOFT, STATES, type TrackedState, totalTracked } from "@/lib/states";
import type { DailyOut, OverviewOut, Totals } from "@/lib/types";
import { useDay } from "@/lib/useDay";

const RANGES = [7, 14, 30] as const;
const STATE_ICON: Record<TrackedState, LucideIcon> = { working: Laptop, phone: Smartphone, idle: Coffee, away: DoorOpen };

// How the table is ordered: the API's ranking (active share, most first) until a column is picked.
type SortKey = "active" | TrackedState;
type Sort = { key: SortKey; dir: "desc" | "asc" } | null;

export default function OverviewPage() {
  const { tz, today, day, isToday, setDay } = useDay();
  const [range, setRange] = useState<(typeof RANGES)[number]>(7);
  const [sort, setSort] = useState<Sort>(null);
  const q = `tz=${encodeURIComponent(tz)}&date=${day}`;
  const refresh = { refreshInterval: isToday ? 10_000 : 0 };
  const { data, error, isLoading } = useSWR<OverviewOut>(`/api/overview?${q}`, refresh);
  const daily = useSWR<DailyOut>(`/api/overview/daily?${q}&days=${range}`, refresh);
  const t = data?.totals;
  const days = daily.data?.days?.length === range ? daily.data.days : undefined; // not the previous range's
  // A day with nothing tracked had 0:00 of each state, but no active share at all (not 0%).
  const points = (pick: (t: Totals) => number | null): SparkPoint[] =>
    (days ?? []).map((d) => ({ date: d.date, value: pick(d.totals) }));
  const trendsLoading = !days && !daily.error; // the day's figures can come first; the trends follow
  const trend = (draw: () => ReactNode, dark = false) =>
    days ? draw() : trendsLoading ? <Skeleton className={cx("h-10 shrink-0", dark ? "w-[220px] bg-white/20" : "w-[104px]")} /> : null;
  const pickSort = (key: SortKey) =>
    setSort((s) => (s?.key !== key ? { key, dir: "desc" } : s.dir === "desc" ? { key, dir: "asc" } : null));

  return (
    <>
      <PageTitle
        title="Overview"
        sub={`Everyone's time for the day, the last ${range} days' trend, and people ranked by active share.`}
        right={
          <div className="flex flex-wrap items-center gap-2">
            <RangePicker value={range} onChange={setRange} />
            <DateNav day={day} today={today} onChange={setDay} />
          </div>
        }
      />
      <ErrorNote error={error ?? daily.error} className="mb-4" />
      {isLoading && !data && <OverviewSkeleton />}
      {data && t && (
        <div className={cx("space-y-6", isLoading && "opacity-60")}>
          <div
            className="grid gap-4 sm:grid-cols-2 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)_minmax(0,1fr)]"
            role={trendsLoading ? "status" : undefined}
          >
            {trendsLoading && <span className="sr-only">Loading…</span>}
            <ActiveHero
              totals={t}
              delta={days ? activeDelta(days) : null}
              trend={trend(
                () => (
                  <Sparkline
                    points={points((x) => x.active_pct)}
                    label="Active share"
                    accent="#ffffff"
                    format={fmtPct}
                    max={100}
                    tone="dark"
                    width={220}
                  />
                ),
                true,
              )}
            />
            {STATES.map((s, i) => (
              <StateTile
                key={s}
                state={s}
                seconds={t[s]}
                share={totalTracked(t) > 0 ? (100 * t[s]) / totalTracked(t) : null}
                index={i + 1}
                pressed={sort?.key === s}
                onClick={() => pickSort(s)}
                trend={trend(() => (
                  <Sparkline points={points((x) => x[s])} label={STATE_LABEL[s]} accent={STATE_COLOR[s]} format={fmtDuration} />
                ))}
              />
            ))}
          </div>

          <Card className="overflow-hidden motion-safe:animate-rise" >
            <CardHeader
              title="People by active share"
              sub={
                sort ? (
                  <>
                    Sorted by {sort.key === "active" ? "active share" : STATE_LABEL[sort.key].toLowerCase()}, {sort.dir === "desc" ? "most" : "least"}{" "}
                    first.{" "}
                    <button type="button" onClick={() => setSort(null)} className="font-medium text-brand hover:underline">
                      Back to the ranking
                    </button>
                  </>
                ) : (
                  "Active share = working ÷ (working + on phone + idle + away). Away counts up to 30 minutes per absence."
                )
              }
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
                    <tr className="border-y border-hairline bg-page/70 text-left text-xs text-ink-2">
                      <th className="py-2.5 pl-5 font-medium">Person</th>
                      <SortHeader label="Active" k="active" sort={sort} onPick={pickSort} className="pr-4" />
                      <th className="w-[28%] py-2.5 pr-6 font-medium">Split</th>
                      {STATES.map((s) => (
                        <SortHeader key={s} label={STATE_LABEL[s]} k={s} sort={sort} onPick={pickSort} className="pr-5" />
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-hairline">
                    {sorted(data.people, sort).map((p, i) => (
                      <tr
                        key={p.id}
                        style={stagger(i, 40)}
                        className="group transition-colors hover:bg-brand-soft/40 motion-safe:animate-rise"
                      >
                        <td className="py-3 pl-5">
                          <Link href={`/person/?id=${p.id}&date=${day}`} className="flex items-center gap-2.5 font-medium group-hover:text-brand">
                            <Avatar personId={p.id} label={p.label} size={30} className="ring-2 ring-white" />
                            {p.label}
                          </Link>
                        </td>
                        <td className="py-3 pr-4 text-right font-semibold tabular">{fmtPct(p.totals.active_pct)}</td>
                        <td className="py-3 pr-6">
                          <SegmentBar totals={p.totals} delay={120 + Math.min(i, 12) * 40} />
                        </td>
                        {STATES.map((s) => (
                          <td key={s} className={cx("py-3 pr-5 text-right", sort?.key === s && "bg-brand-soft/30 font-medium")}>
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
                          <SegmentBar totals={data.unidentified} delay={120 + Math.min(data.people.length, 12) * 40} />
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

function sorted<T extends { totals: Totals }>(people: T[], sort: Sort): T[] {
  if (!sort) return people;
  const val = (p: T) => (sort.key === "active" ? (p.totals.active_pct ?? -1) : p.totals[sort.key]);
  return [...people].sort((a, b) => (sort.dir === "desc" ? val(b) - val(a) : val(a) - val(b)));
}

function SortHeader({
  label,
  k,
  sort,
  onPick,
  className,
}: {
  label: string;
  k: SortKey;
  sort: Sort;
  onPick: (k: SortKey) => void;
  className?: string;
}) {
  const on = sort?.key === k;
  const Arrow = on && sort.dir === "asc" ? ArrowUp : ArrowDown;
  return (
    <th className={cx("py-1.5 text-right font-medium", className)} aria-sort={on ? (sort.dir === "desc" ? "descending" : "ascending") : undefined}>
      <button
        type="button"
        onClick={() => onPick(k)}
        title={`Sort by ${label.toLowerCase()}`}
        className={cx(
          "group inline-flex items-center gap-1 rounded-md px-1.5 py-1 transition-colors hover:bg-wash hover:text-ink",
          "focus-visible:outline-2 focus-visible:outline-brand",
          on && "text-ink",
        )}
      >
        {label}
        <Arrow className={cx("size-3", on ? "opacity-100" : "opacity-0 group-hover:opacity-40")} aria-hidden />
      </button>
    </th>
  );
}

function RangePicker({ value, onChange }: { value: number; onChange: (v: (typeof RANGES)[number]) => void }) {
  return (
    <div role="group" aria-label="Trend over" className="inline-flex rounded-lg border border-hairline bg-surface p-0.5 shadow-card">
      {RANGES.map((r) => (
        <button
          key={r}
          type="button"
          aria-pressed={value === r}
          onClick={() => onChange(r)}
          className={cx(
            "h-8 rounded-md px-3 text-sm font-medium transition-colors",
            "focus-visible:outline-2 focus-visible:outline-brand",
            value === r ? "bg-ink text-white shadow-card" : "text-ink-2 hover:text-ink",
          )}
        >
          {r} days
        </button>
      ))}
    </div>
  );
}

/** The day's headline: everyone's active share, as a number, a ring and a trend, on the brand colour. */
function ActiveHero({ totals, delta, trend }: { totals: Totals; delta: Delta | null; trend: ReactNode }) {
  const pct = totals.active_pct;
  const Arrow = delta?.dir === "up" ? ArrowUpRight : delta?.dir === "down" ? ArrowDownRight : Minus;
  return (
    <div className="relative flex flex-col justify-between overflow-hidden rounded-2xl bg-gradient-to-br from-[#6a52f0] via-[#5b45e0] to-[#3b2bb0] p-5 text-white shadow-[0_18px_40px_-18px_rgba(91,69,224,0.75)] motion-safe:animate-rise sm:col-span-2 xl:col-span-1 xl:row-span-2">
      <span aria-hidden className="pointer-events-none absolute -top-16 -right-10 size-48 rounded-full bg-white/10 blur-2xl" />
      <div className="relative flex items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="text-sm text-white/80">Active share, everyone</div>
          <div className="mt-2 text-[48px] leading-none font-semibold tracking-tight tabular">
            {pct == null ? "–" : <CountUp value={pct} format={fmtPct} />}
          </div>
          {delta && (
            <div className="mt-3 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs">
              <span className="inline-flex items-center gap-0.5 rounded-full bg-white/15 px-2 py-0.5 font-medium">
                <Arrow className="size-3.5" aria-hidden />
                {delta.text}
              </span>
              <span className="text-white/75">{delta.vs}</span>
            </div>
          )}
          <div className="mt-2 text-xs text-white/75">
            {fmtDuration(totals.active_seconds)} working of {fmtDuration(totalTracked(totals))} tracked
          </div>
        </div>
        <ShareRing pct={pct} />
      </div>
      <div className="relative mt-4 flex items-end justify-between gap-3">
        <span className="text-xs text-white/70">Trend</span>
        {trend}
      </div>
    </div>
  );
}

/** Active share as a ring: the filled part is the share. Decorative; the number beside it says the same. */
function ShareRing({ pct }: { pct: number | null }) {
  const r = 30;
  const c = 2 * Math.PI * r;
  const frac = pct == null ? 0 : Math.max(0, Math.min(100, pct)) / 100;
  return (
    <svg width="92" height="92" viewBox="0 0 76 76" aria-hidden className="shrink-0 -rotate-90">
      <circle cx="38" cy="38" r={r} fill="none" stroke="rgba(255,255,255,0.2)" strokeWidth="8" />
      <circle
        cx="38"
        cy="38"
        r={r}
        fill="none"
        stroke="#fff"
        strokeWidth="8"
        strokeLinecap="round"
        strokeDasharray={`${c * frac} ${c}`}
        className="transition-[stroke-dasharray] duration-700 ease-out motion-reduce:transition-none"
      />
    </svg>
  );
}

/** One state's time for the day. Pressing its label or number sorts the table by that state; the trend
 *  beside it has its own hover and keys, so it stays outside the button. */
function StateTile({
  state,
  seconds,
  share,
  index,
  pressed,
  onClick,
  trend,
}: {
  state: TrackedState;
  seconds: number;
  share: number | null;
  index: number;
  pressed: boolean;
  onClick: () => void;
  trend: ReactNode;
}) {
  const Icon = STATE_ICON[state];
  return (
    <div
      style={{ ...stagger(index, 60), backgroundImage: `linear-gradient(180deg, ${STATE_SOFT[state]} 0%, #ffffff 70%)` }}
      className={cx(
        "relative overflow-hidden rounded-2xl border bg-surface p-4 shadow-card transition motion-safe:animate-rise",
        "hover:-translate-y-0.5 hover:shadow-[0_12px_28px_-14px_rgba(15,23,42,0.35)] motion-reduce:hover:translate-y-0",
        pressed ? "border-ink/40 ring-2 ring-ink/10" : "border-hairline",
      )}
    >
      <span aria-hidden className="absolute inset-x-0 top-0 h-1" style={{ background: STATE_COLOR[state] }} />
      <div className="flex items-end justify-between gap-3">
        <button
          type="button"
          aria-pressed={pressed}
          onClick={onClick}
          title={`Sort the table by ${STATE_LABEL[state].toLowerCase()}`}
          className="min-w-0 flex-1 rounded-lg text-left focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brand"
        >
          <span className="flex items-center gap-2 text-sm text-ink-2">
            <span className="flex size-7 items-center justify-center rounded-lg bg-white/80 shadow-card" style={{ color: STATE_COLOR[state] }}>
              <Icon className="size-4" aria-hidden />
            </span>
            {STATE_LABEL[state]}
          </span>
          <span className="mt-2.5 block text-[26px] leading-none font-semibold tracking-tight tabular">
            <CountUp value={seconds} format={fmtDuration} />
          </span>
          <span className="mt-1.5 block text-xs text-ink-2">{share == null ? "Nothing tracked" : `${fmtPct(share)} of tracked time`}</span>
        </button>
        {trend}
      </div>
    </div>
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
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)_minmax(0,1fr)]">
        {[0, 1, 2, 3, 4].map((i) => (
          <div key={i} className={cx("rounded-2xl border border-hairline bg-surface p-4", i === 0 && "sm:col-span-2 xl:col-span-1 xl:row-span-2")}>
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
