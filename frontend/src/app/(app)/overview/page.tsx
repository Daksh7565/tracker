"use client";

import Link from "next/link";
import useSWR from "swr";

import { Avatar } from "@/components/Avatar";
import { DateNav } from "@/components/DateNav";
import { SegmentBar } from "@/components/SegmentBar";
import { Card, CardHeader, Empty, ErrorNote, PageTitle, Spinner, StatTile, StateLegend, TimeCell, cx } from "@/components/ui";
import { fmtDuration, fmtPct } from "@/lib/format";
import { STATE_COLOR, STATE_LABEL, STATES, totalTracked } from "@/lib/states";
import type { OverviewOut } from "@/lib/types";
import { useDay } from "@/lib/useDay";

export default function OverviewPage() {
  const { tz, today, day, isToday, setDay } = useDay();
  const { data, error, isLoading } = useSWR<OverviewOut>(`/api/overview?tz=${encodeURIComponent(tz)}&date=${day}`, {
    refreshInterval: isToday ? 10_000 : 0,
  });
  const t = data?.totals;
  const tracked = t ? totalTracked(t) : 0;

  return (
    <>
      <PageTitle
        title="Overview"
        sub="The day's time for everyone, and people ranked by active share."
        right={<DateNav day={day} today={today} onChange={setDay} />}
      />
      <ErrorNote error={error} className="mb-4" />
      {isLoading && !data && <Spinner />}
      {data && t && (
        <div className={cx("space-y-5", isLoading && "opacity-60")}>
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1.2fr)_repeat(4,minmax(0,1fr))]">
            <div className="rounded-lg border border-hairline bg-surface px-5 py-4">
              <div className="text-sm text-ink-2">Active time, everyone</div>
              <div className="mt-1 text-5xl font-semibold tracking-tight">{fmtPct(t.active_pct)}</div>
              <div className="mt-1 text-sm text-ink-2">
                {fmtDuration(t.active_seconds)} working of {fmtDuration(tracked)} tracked
              </div>
            </div>
            {STATES.map((s) => (
              <StatTile key={s} label={STATE_LABEL[s]} value={fmtDuration(t[s])} dot={STATE_COLOR[s]} />
            ))}
          </div>

          <Card>
            <CardHeader
              title="People by active share"
              sub="Active share = working ÷ (working + on phone + idle + away). Away counts up to 30 minutes per absence."
              right={<StateLegend />}
            />
            {data.people.length === 0 && totalTracked(data.unidentified) === 0 ? (
              <Empty title={isToday ? "No time tracked yet today" : "No time tracked this day"} />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-sm">
                  <thead>
                    <tr className="border-y border-hairline text-left text-xs text-ink-2">
                      <th className="w-10 py-2 pl-5 font-medium">#</th>
                      <th className="py-2 font-medium">Person</th>
                      <th className="py-2 pr-4 text-right font-medium">Active</th>
                      <th className="w-[28%] py-2 pr-6 font-medium">Split</th>
                      {STATES.map((s) => (
                        <th key={s} className="py-2 pr-4 text-right font-medium">
                          {STATE_LABEL[s]}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-hairline">
                    {data.people.map((p, i) => (
                      <tr key={p.id} className="hover:bg-wash/60">
                        <td className="py-2.5 pl-5 text-ink-2 tabular">{i + 1}</td>
                        <td className="py-2.5">
                          <Link href={`/person/?id=${p.id}&date=${day}`} className="flex items-center gap-2.5 font-medium hover:underline">
                            <Avatar personId={p.id} label={p.label} size={28} />
                            {p.label}
                          </Link>
                        </td>
                        <td className="py-2.5 pr-4 text-right font-semibold tabular">{fmtPct(p.totals.active_pct)}</td>
                        <td className="py-2.5 pr-6">
                          <SegmentBar totals={p.totals} />
                        </td>
                        {STATES.map((s) => (
                          <td key={s} className="py-2.5 pr-4 text-right">
                            <TimeCell seconds={p.totals[s]} />
                          </td>
                        ))}
                      </tr>
                    ))}
                    {totalTracked(data.unidentified) > 0 && (
                      <tr className="text-ink-2">
                        <td className="py-2.5 pl-5" />
                        <td className="py-2.5">Unidentified</td>
                        <td className="py-2.5 pr-4 text-right tabular">{fmtPct(data.unidentified.active_pct)}</td>
                        <td className="py-2.5 pr-6">
                          <SegmentBar totals={data.unidentified} />
                        </td>
                        {STATES.map((s) => (
                          <td key={s} className="py-2.5 pr-4 text-right">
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
