"use client";

import { useState } from "react";

import { useNow } from "./clock";
import { browserTz, dayIn } from "./format";

/** The day a page shows: today (following midnight) until the user picks another. */
export function useDay(initial: string | null = null) {
  const tz = browserTz();
  const now = useNow();
  const today = dayIn(tz, now);
  const [picked, setPicked] = useState<string | null>(initial && initial !== today ? initial : null);
  const day = picked ?? today;
  return { tz, today, day, isToday: day === today, setDay: setPicked };
}
