"use client";

import { CalendarClock, ChevronRight, Eye } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import useSWR from "swr";

import { Avatar } from "@/components/Avatar";
import { DailyChart } from "@/components/DailyChart";
import { DateNav } from "@/components/DateNav";
import { Timeline } from "@/components/Timeline";
import { Card, CardHeader, ErrorNote, Loading, Skeleton, StatTile, StateBadge, cx } from "@/components/ui";
import { useNow } from "@/lib/clock";
import { dayIn, fmtDay, fmtDuration, fmtPct, fmtTime } from "@/lib/format";
import { STATE_COLOR, STATE_LABEL, STATES } from "@/lib/states";
import type { DailyOut, Person, TimelineOut } from "@/lib/types";
import { useDay } from "@/lib/useDay";

// A static export can't have /person/<id> pages for people who don't exist yet, so the id is in the
// query string: /person/?id=...&date=...
export default function PersonPage() {
  return (
    <Suspense fallback={<PersonSkeleton />}>
      <PersonView />
    </Suspense>
  );
}

function PersonView() {
  const params = useSearchParams();
  const id = params.get("id");
  const { tz, today, day, isToday, setDay } = useDay(params.get("date"));
  const [range, setRange] = useState<7 | 30>(7);
  const now = useNow();
  const q = `tz=${encodeURIComponent(tz)}&date=${day}`;
  const refresh = { refreshInterval: isToday ? 10_000 : 0 };
  const person = useSWR<Person>(id ? `/api/people/${id}?${q}` : null, refresh);
  const timeline = useSWR<TimelineOut>(id ? `/api/people/${id}/timeline?${q}` : null, refresh);
  const daily = useSWR<DailyOut>(id ? `/api/people/${id}/daily?${q}&days=${range}` : null, refresh);

  if (!id) return <ErrorNote error="No person chosen." />;
  const p = person.data;
  const t = timeline.data?.totals ?? p?.totals;
  const since = p?.state_since ? fmtDuration((now - Date.parse(p.state_since)) / 1000) : undefined;

  return (
    <>
      <nav aria-label="Breadcrumb" className="mb-4 flex items-center gap-1.5 text-sm text-ink-2">
        <Link href="/people/" className="hover:text-ink">
          People
        </Link>
        <ChevronRight className="size-3.5" aria-hidden />
        <span className="text-ink">{p?.label ?? "…"}</span>
      </nav>
      <ErrorNote error={person.error} className="mb-4" />
      {!p && !person.error && <PersonSkeleton />}
      {p && (
        <>
          <Card className="mb-6 flex flex-wrap items-center gap-5 p-5">
            <Avatar personId={p.id} label={p.label} hasThumbnail={p.has_thumbnail} size={72} className="ring-4 ring-wash" />
            <div className="min-w-0 flex-1">
              <h1 className="text-[26px] leading-tight font-semibold tracking-tight">{p.label}</h1>
              <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-sm text-ink-2">
                {p.current_state === "not_monitored" ? (
                  <span className="inline-flex items-center gap-1.5">
                    <Eye className="size-4" aria-hidden /> Not in view now
                  </span>
                ) : (
                  <StateBadge state={p.current_state} since={since} className="text-ink" />
                )}
                <span className="inline-flex items-center gap-1.5">
                  <CalendarClock className="size-4" aria-hidden />
                  First seen {fmtDay(dayIn(tz, Date.parse(p.first_seen_at)), { weekday: undefined })}
                </span>
                <span>
                  Last seen {fmtDay(dayIn(tz, Date.parse(p.last_seen_at)), { weekday: undefined })} {fmtTime(p.last_seen_at, tz)}
                </span>
              </div>
            </div>
          </Card>

          <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
            <DateNav day={day} today={today} onChange={setDay} />
            <div className="flex items-center gap-2">
              <span className="text-sm text-ink-2">Daily totals</span>
              <div className="flex rounded-lg border border-hairline bg-surface p-0.5 shadow-card">
                {([7, 30] as const).map((n) => (
                  <button
                    key={n}
                    type="button"
                    aria-pressed={range === n}
                    onClick={() => setRange(n)}
                    className={cx(
                      "h-7 rounded-md px-3 text-sm focus-visible:outline-2 focus-visible:outline-brand",
                      range === n ? "bg-brand-soft font-medium text-brand" : "text-ink-2 hover:text-ink",
                    )}
                  >
                    {n} days
                  </button>
                ))}
              </div>
            </div>
          </div>

          {t && (
            <div className={cx("mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-5", timeline.isLoading && "opacity-60")}>
              <StatTile label="Active share" value={fmtPct(t.active_pct)} hint={`${fmtDuration(t.active_seconds)} working`} />
              {STATES.map((s) => (
                <StatTile key={s} label={STATE_LABEL[s]} value={fmtDuration(t[s])} dot={STATE_COLOR[s]} />
              ))}
            </div>
          )}

          <Card className="mb-6">
            <CardHeader title="The day" sub={isToday ? "Today so far" : fmtDay(day)} />
            <div className="px-5 pb-5">
              <ErrorNote error={timeline.error} />
              {timeline.data ? (
                <Timeline segments={timeline.data.segments} day={day} tz={tz} now={now} />
              ) : (
                !timeline.error && (
                  <Loading>
                    <Skeleton className="h-7" />
                  </Loading>
                )
              )}
            </div>
          </Card>

          <Card>
            <CardHeader title={`Daily totals, last ${range} days`} sub={`Up to ${fmtDay(day)}`} />
            <div className="px-5 pb-5">
              <ErrorNote error={daily.error} />
              {daily.data ? (
                <DailyChart days={daily.data.days} />
              ) : (
                !daily.error && (
                  <Loading>
                    <Skeleton className="h-56" />
                  </Loading>
                )
              )}
            </div>
          </Card>
        </>
      )}
    </>
  );
}

function PersonSkeleton() {
  return (
    <Loading className="space-y-6">
      <div className="flex items-center gap-5 rounded-xl border border-hairline bg-surface p-5">
        <Skeleton className="size-[72px] rounded-full" />
        <div className="space-y-2.5">
          <Skeleton className="h-7 w-36" />
          <Skeleton className="h-4 w-72" />
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {[0, 1, 2, 3, 4].map((i) => (
          <Skeleton key={i} className="h-24 rounded-xl" />
        ))}
      </div>
      <Skeleton className="h-32 rounded-xl" />
    </Loading>
  );
}
