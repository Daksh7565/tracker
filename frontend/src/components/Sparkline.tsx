"use client";

import { type KeyboardEvent, type MouseEvent, useState } from "react";

import { fmtDay } from "@/lib/format";

const WIDTH = 104;
const H = 40;
const PAD = 5;
const LINE = "#a3aab6"; // the de-emphasis grey: the trend is context, the chosen day is the accent
const BASE = "#e3e6eb"; // the zero line, quieter still
// On a coloured tile (Overview's headline): the same roles in white.
const DARK = { line: "rgba(255,255,255,0.6)", base: "rgba(255,255,255,0.22)", ring: "rgba(255,255,255,0.0)", cursor: "rgba(255,255,255,0.45)" };

export type SparkPoint = { date: string; value: number | null }; // null: nothing tracked that day

/**
 * A stat tile's trend (dataviz: the trend line in the de-emphasis hue, the current day in the accent).
 * Hover, or focus and the arrow keys, show each day's value; the accessible name lists them all, so
 * nothing is only in the tooltip.
 */
export function Sparkline({
  points,
  label,
  accent,
  format,
  max,
  tone = "light",
  width = WIDTH,
}: {
  points: SparkPoint[];
  label: string;
  accent: string;
  format: (v: number) => string;
  max?: number;
  tone?: "light" | "dark";
  width?: number;
}) {
  const W = width;
  const line = tone === "dark" ? DARK.line : LINE;
  const base = tone === "dark" ? DARK.base : BASE;
  const ring = tone === "dark" ? "transparent" : "#fff";
  const [shown, setShown] = useState<number | null>(null);
  const last = points.length - 1;
  const known = points.map((p) => p.value).filter((v): v is number => v != null);
  if (last < 1 || known.length === 0) return null;
  const top = max ?? Math.max(1, ...known);
  const x = (i: number) => PAD + (i * (W - 2 * PAD)) / last;
  const y = (v: number) => H - PAD - (v / top) * (H - 2 * PAD);

  let d = "";
  let pen = false;
  points.forEach((p, i) => {
    if (p.value == null) {
      pen = false;
      return;
    }
    d += `${pen ? "L" : "M"}${x(i).toFixed(1)} ${y(p.value).toFixed(1)}`;
    pen = true;
  });

  const day = (i: number) => fmtDay(points[i].date, { year: undefined });
  const said = (i: number) => (points[i].value == null ? "nothing tracked" : format(points[i].value as number));
  const name = `${label}, last ${points.length} days: ${points.map((_, i) => `${day(i)} ${said(i)}`).join("; ")}`;
  const clamp = (i: number) => Math.max(0, Math.min(last, i));

  const onMove = (e: MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    setShown(clamp(Math.round(((e.clientX - r.left - PAD) / (W - 2 * PAD)) * last)));
  };
  const onKey = (e: KeyboardEvent<SVGSVGElement>) => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      setShown((s) => clamp((s ?? last) + (e.key === "ArrowLeft" ? -1 : 1)));
    }
  };
  const dot = (i: number, fill: string) => {
    const v = points[i].value;
    return v == null ? null : <circle cx={x(i)} cy={y(v)} r="4" fill={fill} stroke={ring} strokeWidth="2" />;
  };
  // A day with no neighbour to join draws no line, so it gets a small dot of its own.
  const alone = points.flatMap((p, i) =>
    p.value != null && i !== last && points[i - 1]?.value == null && points[i + 1]?.value == null ? [i] : [],
  );

  return (
    <div className="relative shrink-0">
      <svg
        width={W}
        height={H}
        role="img"
        aria-label={name}
        tabIndex={0}
        onMouseMove={onMove}
        onMouseLeave={() => setShown(null)}
        onFocus={() => setShown(last)}
        onBlur={() => setShown(null)}
        onKeyDown={onKey}
        className="block overflow-visible rounded-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
      >
        {/* The zero line: shows the whole period even when only some days have data. */}
        <line x1={PAD} x2={W - PAD} y1={H - PAD} y2={H - PAD} stroke={base} strokeWidth="1" />
        {shown != null && (
          <line x1={x(shown)} x2={x(shown)} y1={1} y2={H - 1} stroke={tone === "dark" ? DARK.cursor : "#c2c2c2"} strokeWidth="1" />
        )}
        {/* Drawn in from left to right when it appears (pathLength 1 makes the dash the whole line). */}
        <path
          key={d}
          d={d}
          fill="none"
          stroke={line}
          strokeWidth="2"
          strokeLinejoin="round"
          strokeLinecap="round"
          pathLength={1}
          strokeDasharray="1"
          className="motion-safe:animate-draw"
        />
        {alone.map((i) => (
          <circle key={i} cx={x(i)} cy={y(points[i].value as number)} r="2.5" fill={line} />
        ))}
        {dot(last, accent)}
        {shown != null && shown !== last && dot(shown, tone === "dark" ? "#ffffff" : "#5d6676")}
      </svg>
      {shown != null && (
        <div
          aria-hidden
          className="pointer-events-none absolute bottom-full z-20 mb-1.5 -translate-x-1/2 rounded-md bg-ink px-2 py-1 text-[11px] whitespace-nowrap text-white shadow-float"
          style={{ left: x(shown) }}
        >
          {day(shown)} · <span className="font-semibold">{said(shown)}</span>
        </div>
      )}
    </div>
  );
}
