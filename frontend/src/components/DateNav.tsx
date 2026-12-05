"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";

import { fmtDay, shiftDay } from "@/lib/format";

import { Button } from "./ui";

/** Previous / next day, and back to today. The one filter row above everything it scopes. */
export function DateNav({ day, today, onChange }: { day: string; today: string; onChange: (day: string | null) => void }) {
  const isToday = day === today;
  return (
    <div className="flex items-center gap-1.5">
      <Button size="sm" variant="secondary" aria-label="Previous day" onClick={() => onChange(shiftDay(day, -1))}>
        <ChevronLeft className="size-4" aria-hidden />
      </Button>
      <div className="min-w-40 text-center text-sm font-medium" aria-live="polite">
        {isToday ? `Today, ${fmtDay(day, { weekday: undefined, year: undefined })}` : fmtDay(day)}
      </div>
      <Button
        size="sm"
        variant="secondary"
        aria-label="Next day"
        disabled={isToday}
        onClick={() => onChange(shiftDay(day, 1) === today ? null : shiftDay(day, 1))}
      >
        <ChevronRight className="size-4" aria-hidden />
      </Button>
      {!isToday && (
        <Button size="sm" variant="ghost" onClick={() => onChange(null)}>
          Today
        </Button>
      )}
    </div>
  );
}
