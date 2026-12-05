"use client";

import { ChevronRight, Users } from "lucide-react";
import Link from "next/link";
import useSWR from "swr";

import { Avatar } from "@/components/Avatar";
import { DateNav } from "@/components/DateNav";
import { SegmentBar } from "@/components/SegmentBar";
import { Card, Empty, ErrorNote, Loading, PageTitle, Pill, Skeleton, StateBadge, StateLegend, cx } from "@/components/ui";
import { useNow } from "@/lib/clock";
import { fmtDuration, fmtPct } from "@/lib/format";
import { STATE_LABEL, STATES, totalTracked } from "@/lib/states";
import type { PeopleOut, Person, Totals } from "@/lib/types";
import { useDay } from "@/lib/useDay";

const GRID = "grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4";

export default function PeoplePage() {
  const { tz, today, day, isToday, setDay } = useDay();
  const { data, error, isLoading } = useSWR<PeopleOut>(`/api/people?tz=${encodeURIComponent(tz)}&date=${day}`, {
    refreshInterval: isToday ? 10_000 : 0,
  });
  const people = data?.people ?? [];
  const seen = people.filter((p) => totalTracked(p.totals) > 0 || p.current_state !== "not_monitored");
  const notSeen = people.filter((p) => !seen.includes(p));
  const inView = people.filter((p) => p.current_state !== "not_monitored").length;

  return (
    <>
      <PageTitle
        title="People"
        sub="Everyone the cameras have recognised. Time is counted per day, in your timezone."
        right={<DateNav day={day} today={today} onChange={setDay} />}
      />
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <StateLegend />
        {data && (
          <div className="flex items-center gap-2">
            <Pill>{`${seen.length} seen ${isToday ? "today" : "this day"}`}</Pill>
            {isToday && <Pill tone={inView ? "good" : "neutral"} dot={inView ? "#0aac23" : undefined}>{`${inView} in view now`}</Pill>}
          </div>
        )}
      </div>
      <ErrorNote error={error} className="mb-4" />
      {isLoading && !data && <PeopleSkeleton />}
      {data && people.length === 0 && (
        <Card>
          <Empty icon={Users} title="Nobody yet">
            People appear here once a camera has run and recognised someone.
          </Empty>
        </Card>
      )}
      <div className={cx(GRID, isLoading && data && "opacity-60")}>
        {seen.map((p) => (
          <PersonCard key={p.id} p={p} day={day} isToday={isToday} />
        ))}
        {data && totalTracked(data.unidentified) > 0 && <UnidentifiedCard totals={data.unidentified} />}
      </div>
      {notSeen.length > 0 && (
        <>
          <h2 className="mt-10 mb-3 text-sm font-semibold text-ink-2">Not seen {isToday ? "today" : "this day"}</h2>
          <div className="flex flex-wrap gap-2">
            {notSeen.map((p) => (
              <Link
                key={p.id}
                href={`/person/?id=${p.id}&date=${day}`}
                className="flex items-center gap-2 rounded-full border border-hairline bg-surface py-1 pr-3 pl-1 text-sm shadow-card hover:border-brand/30"
              >
                <Avatar personId={p.id} label={p.label} hasThumbnail={p.has_thumbnail} size={26} />
                {p.label}
              </Link>
            ))}
          </div>
        </>
      )}
    </>
  );
}

function PersonCard({ p, day, isToday }: { p: Person; day: string; isToday: boolean }) {
  const now = useNow();
  const since = p.state_since && isToday ? fmtDuration((now - Date.parse(p.state_since)) / 1000) : undefined;
  return (
    <Link href={`/person/?id=${p.id}&date=${day}`} className="group block rounded-xl focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
      <Card className="h-full p-5 transition-all group-hover:-translate-y-0.5 group-hover:border-brand/30 group-hover:shadow-float motion-reduce:group-hover:translate-y-0">
        <div className="flex items-center gap-3">
          <Avatar personId={p.id} label={p.label} hasThumbnail={p.has_thumbnail} size={48} />
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1 truncate font-semibold">
              {p.label}
              <ChevronRight className="size-4 text-ink-2 opacity-0 transition-opacity group-hover:opacity-100" aria-hidden />
            </div>
            {p.current_state === "not_monitored" ? (
              <div className="text-sm text-ink-2">Not in view now</div>
            ) : (
              <StateBadge state={p.current_state} since={since} className="text-ink-2" />
            )}
          </div>
          <div className="text-right">
            <div className="text-2xl leading-none font-semibold tracking-tight tabular">{fmtPct(p.totals.active_pct)}</div>
            <div className="mt-1 text-xs text-ink-2">active</div>
          </div>
        </div>
        <TotalsBlock totals={p.totals} />
      </Card>
    </Link>
  );
}

function UnidentifiedCard({ totals }: { totals: Totals }) {
  return (
    <Card className="h-full border-dashed bg-page p-5 shadow-none">
      <div className="flex items-center gap-3">
        <div className="flex size-12 items-center justify-center rounded-full border border-dashed border-hairline bg-surface text-ink-2">?</div>
        <div>
          <div className="font-semibold">Unidentified</div>
          <div className="text-sm text-ink-2">Time before a face was recognised</div>
        </div>
      </div>
      <TotalsBlock totals={totals} />
    </Card>
  );
}

function TotalsBlock({ totals }: { totals: Totals }) {
  return (
    <>
      <SegmentBar totals={totals} className="mt-5" />
      <dl className="mt-3 grid grid-cols-4 gap-2 text-sm">
        {STATES.map((s) => (
          <div key={s}>
            <dt className="text-xs text-ink-2">{STATE_LABEL[s]}</dt>
            <dd className={cx("mt-0.5 font-medium tabular", totals[s] === 0 && "font-normal text-ink-2")}>{fmtDuration(totals[s])}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}

function PeopleSkeleton() {
  return (
    <Loading className={GRID}>
      {[0, 1, 2].map((i) => (
        <div key={i} className="rounded-xl border border-hairline bg-surface p-5">
          <div className="flex items-center gap-3">
            <Skeleton className="size-12 rounded-full" />
            <div className="flex-1 space-y-2">
              <Skeleton className="h-4 w-24" />
              <Skeleton className="h-3 w-32" />
            </div>
            <Skeleton className="h-7 w-12" />
          </div>
          <Skeleton className="mt-5 h-2 rounded-full" />
          <div className="mt-3 grid grid-cols-4 gap-2">
            {[0, 1, 2, 3].map((j) => (
              <Skeleton key={j} className="h-8" />
            ))}
          </div>
        </div>
      ))}
    </Loading>
  );
}
