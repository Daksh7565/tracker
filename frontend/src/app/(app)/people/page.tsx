"use client";

import Link from "next/link";
import useSWR from "swr";

import { Avatar } from "@/components/Avatar";
import { DateNav } from "@/components/DateNav";
import { SegmentBar } from "@/components/SegmentBar";
import { Card, Empty, ErrorNote, PageTitle, Spinner, StateBadge, StateLegend, cx } from "@/components/ui";
import { useNow } from "@/lib/clock";
import { fmtDuration, fmtPct } from "@/lib/format";
import { STATE_LABEL, STATES, totalTracked } from "@/lib/states";
import type { PeopleOut, Person, Totals } from "@/lib/types";
import { useDay } from "@/lib/useDay";

export default function PeoplePage() {
  const { tz, today, day, isToday, setDay } = useDay();
  const { data, error, isLoading } = useSWR<PeopleOut>(`/api/people?tz=${encodeURIComponent(tz)}&date=${day}`, {
    refreshInterval: isToday ? 10_000 : 0,
  });
  const people = data?.people ?? [];
  const seen = people.filter((p) => totalTracked(p.totals) > 0 || p.current_state !== "not_monitored");
  const notSeen = people.filter((p) => !seen.includes(p));

  return (
    <>
      <PageTitle
        title="People"
        sub="Everyone the cameras have recognised. Time is counted per day, in your timezone."
        right={<DateNav day={day} today={today} onChange={setDay} />}
      />
      <StateLegend className="mb-4" />
      <ErrorNote error={error} className="mb-4" />
      {isLoading && !data && <Spinner />}
      {data && people.length === 0 && (
        <Card>
          <Empty title="Nobody yet">People appear here once a camera has run and recognised someone.</Empty>
        </Card>
      )}
      <div className={cx("grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4", isLoading && data && "opacity-60")}>
        {seen.map((p) => (
          <PersonCard key={p.id} p={p} day={day} isToday={isToday} />
        ))}
        {data && totalTracked(data.unidentified) > 0 && <UnidentifiedCard totals={data.unidentified} />}
      </div>
      {notSeen.length > 0 && (
        <>
          <h2 className="mt-8 mb-3 text-sm font-medium text-ink-2">Not seen {isToday ? "today" : "this day"}</h2>
          <div className="flex flex-wrap gap-2">
            {notSeen.map((p) => (
              <Link
                key={p.id}
                href={`/person/?id=${p.id}&date=${day}`}
                className="flex items-center gap-2 rounded-full border border-hairline bg-surface py-1 pr-3 pl-1 text-sm hover:bg-wash"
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
    <Link href={`/person/?id=${p.id}&date=${day}`} className="group block">
      <Card className="h-full p-5 transition-shadow group-hover:shadow-sm group-focus-visible:outline-2 group-focus-visible:outline-ink">
        <div className="flex items-center gap-3">
          <Avatar personId={p.id} label={p.label} hasThumbnail={p.has_thumbnail} size={48} />
          <div className="min-w-0">
            <div className="truncate font-semibold">{p.label}</div>
            {p.current_state === "not_monitored" ? (
              <div className="text-sm text-ink-2">Not in view now</div>
            ) : (
              <StateBadge state={p.current_state} since={since} className="text-ink-2" />
            )}
          </div>
          <div className="ml-auto text-right">
            <div className="text-xl font-semibold">{fmtPct(p.totals.active_pct)}</div>
            <div className="text-xs text-ink-2">active</div>
          </div>
        </div>
        <TotalsBlock totals={p.totals} />
      </Card>
    </Link>
  );
}

function UnidentifiedCard({ totals }: { totals: Totals }) {
  return (
    <Card className="h-full border-dashed p-5">
      <div className="flex items-center gap-3">
        <div className="flex size-12 items-center justify-center rounded-full bg-wash text-ink-2">?</div>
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
      <SegmentBar totals={totals} className="mt-4" />
      <dl className="mt-3 grid grid-cols-4 gap-2 text-sm">
        {STATES.map((s) => (
          <div key={s}>
            <dt className="text-xs text-ink-2">{STATE_LABEL[s]}</dt>
            <dd className={cx("tabular", totals[s] === 0 && "text-ink-2")}>{fmtDuration(totals[s])}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}
