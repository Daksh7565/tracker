"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import useSWR from "swr";

import { Avatar } from "@/components/Avatar";
import { DailyChart } from "@/components/DailyChart";
import { DateNav } from "@/components/DateNav";
import { Timeline } from "@/components/Timeline";
import { Button, Card, CardHeader, ErrorNote, Spinner, StatTile, StateBadge, cx } from "@/components/ui";
import { useNow } from "@/lib/clock";
import { dayIn, fmtDay, fmtDuration, fmtPct, fmtTime } from "@/lib/format";
import { STATE_COLOR, STATE_LABEL, STATES } from "@/lib/states";
import type { DailyOut, Person, TimelineOut } from "@/lib/types";
import { useDay } from "@/lib/useDay";

// A static export can't have /person/<id> pages for people who don't exist yet, so the id is in the
// query string: /person/?id=...&date=...
export default function PersonPage() {
  return (
    <Suspense fallback={<Spinner />}>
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
      <Link href="/people/" className="mb-4 inline-flex items-center gap-1.5 text-sm text-ink-2 hover:text-ink">
        <ArrowLeft className="size-4" aria-hidden /> People
      </Link>
      <ErrorNote error={person.error} className="mb-4" />
      {!p && !person.error && <Spinner />}
      {p && (
        <>
          <div className="mb-5 flex flex-wrap items-center gap-4">
            <Avatar personId={p.id} label={p.label} hasThumbnail={p.has_thumbnail} size={64} />
            <div className="min-w-0">
              <h1 className="text-2xl font-semibold tracking-tight">{p.label}</h1>
              <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-2">
                {p.current_state === "not_monitored" ? (
                  <span>Not in view now</span>
                ) : (
                  <StateBadge state={p.current_state} since={since} className="text-ink" />
                )}
                <span>First seen {fmtDay(dayIn(tz, Date.parse(p.first_seen_at)), { weekday: undefined })}</span>
                <span>
                  Last seen {fmtDay(dayIn(tz, Date.parse(p.last_seen_at)), { weekday: undefined })}{" "}
                  {fmtTime(p.last_seen_at, tz)}
                </span>
              </div>
            </div>
          </div>

          <div className="mb-5 flex flex-wrap items-center gap-3">
            <DateNav day={day} today={today} onChange={setDay} />
            <div className="flex items-center gap-1.5 border-l border-hairline pl-3">
              <span className="text-sm text-ink-2">Daily totals</span>
              {([7, 30] as const).map((n) => (
                <Button key={n} size="sm" variant={range === n ? "secondary" : "ghost"} aria-pressed={range === n} onClick={() => setRange(n)}>
                  {n} days
                </Button>
              ))}
            </div>
          </div>

          {t && (
            <div className={cx("mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-5", timeline.isLoading && "opacity-60")}>
              <StatTile label="Active" value={fmtPct(t.active_pct)} hint={`${fmtDuration(t.active_seconds)} working`} />
              {STATES.map((s) => (
                <StatTile key={s} label={STATE_LABEL[s]} value={fmtDuration(t[s])} dot={STATE_COLOR[s]} />
              ))}
            </div>
          )}

          <Card className="mb-5">
            <CardHeader title="The day" sub={isToday ? "Today so far" : fmtDay(day)} />
            <div className="px-5 pb-5">
              <ErrorNote error={timeline.error} />
              {timeline.data ? <Timeline segments={timeline.data.segments} day={day} tz={tz} now={now} /> : !timeline.error && <Spinner />}
            </div>
          </Card>

          <Card>
            <CardHeader title={`Daily totals, last ${range} days`} sub={`Up to ${fmtDay(day)}`} />
            <div className="px-5 pb-5">
              <ErrorNote error={daily.error} />
              {daily.data ? <DailyChart days={daily.data.days} /> : !daily.error && <Spinner />}
            </div>
          </Card>
        </>
      )}
    </>
  );
}
