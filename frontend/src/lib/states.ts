import type { Totals } from "./types";

// The four tracked states, in the order used everywhere (legends, stacks, tables).
export const STATES = ["working", "phone", "idle", "away"] as const;
export type TrackedState = (typeof STATES)[number];

// Validated with the dataviz skill's validate_palette.js (--pairs all): every pair stays distinguishable
// under protanopia and deuteranopia. Colour never stands alone: a label is always next to it.
export const STATE_COLOR: Record<string, string> = {
  working: "#00b894",
  phone: "#f47230",
  idle: "#257de0",
  away: "#c2c2c2",
  left: "#c2c2c2",
};

// Background tints of the same hues (globals.css --color-*-soft). Text on them stays ink.
export const STATE_SOFT: Record<string, string> = {
  working: "#e3f7f1",
  phone: "#fdeee6",
  idle: "#e7f0fc",
  away: "#f0f1f3",
  left: "#f0f1f3",
};

export const STATE_LABEL: Record<string, string> = {
  working: "Working",
  phone: "On phone",
  idle: "Idle",
  away: "Away",
  left: "Left for the day",
  not_monitored: "Not monitored",
};

export function totalTracked(t: Totals): number {
  return t.working + t.phone + t.idle + t.away;
}
