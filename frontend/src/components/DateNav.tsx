"use client";

import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";

import { fmtDay, shiftDay } from "@/lib/format";

import { Button } from "./ui";

const SIDE =
  "flex h-9 w-9 items-center justify-center text-ink-2 hover:bg-wash hover:text-ink disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand";

/** Previous / next day, and back to today. The one filter row above everything it scopes. */
export function DateNav({ day, today, onChange }: { day: string; today: string; onChange: (day: string | null) => void }) {
  const isToday = day === today;
  return (
    <div className="flex items-center gap-2">
      <div className="flex items-center overflow-hidden rounded-lg border border-hairline bg-surface shadow-card">
        <button type="button" className={SIDE} aria-label="Previous day" onClick={() => onChange(shiftDay(day, -1))}>
          <ChevronLeft className="size-4" aria-hidden />
        </button>
        <div
          className="flex h-9 min-w-44 items-center justify-center gap-2 border-x border-hairline px-3 text-sm font-medium"
          aria-live="polite"
        >
          <CalendarDays className="size-4 text-ink-2" aria-hidden />
          {isToday ? `Today, ${fmtDay(day, { weekday: undefined, year: undefined })}` : fmtDay(day)}
        </div>
        <button
          type="button"
          className={SIDE}
          aria-label="Next day"
          disabled={isToday}
          onClick={() => onChange(shiftDay(day, 1) === today ? null : shiftDay(day, 1))}
        >
          <ChevronRight className="size-4" aria-hidden />
        </button>
      </div>
      {!isToday && (
        <Button size="sm" variant="ghost" onClick={() => onChange(null)}>
          Today
        </Button>
      )}
    </div>
  );
}
