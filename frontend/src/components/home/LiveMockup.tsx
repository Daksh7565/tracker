"use client";

import { UserRound } from "lucide-react";
import { useState } from "react";

import { useNow } from "@/lib/clock";
import { fmtDuration } from "@/lib/format";
import { STATE_COLOR, STATE_LABEL } from "@/lib/states";

// A drawing of the Live page for the Home page: drawn shapes, never a camera picture (the stock clips
// stay out of the repo). The timers tick so it reads as live; the numbers are made up.
const PEOPLE = [
  { label: "Person 1", state: "working", seconds: 2 * 3600 + 14 * 60 + 5 },
  { label: "Person 2", state: "phone", seconds: 41 },
  { label: "Person 3", state: "idle", seconds: 3 * 60 + 12 },
] as const;

const DAY = [
  { state: "working", pct: 71 },
  { state: "phone", pct: 9 },
  { state: "idle", pct: 14 },
  { state: "away", pct: 6 },
] as const;

const INK = "#0b1220";

export function LiveMockup() {
  const now = useNow();
  const [t0] = useState(() => Date.now());
  const elapsed = now ? Math.max(0, (now - t0) / 1000) : 0;

  return (
    <figure className="relative">
      <div
        role="img"
        aria-label="Illustration of the Live page: a camera view with three people in coloured boxes, working, on the phone and idle, and the list of people in view with their timers."
        className="overflow-hidden rounded-2xl border border-hairline bg-surface shadow-float"
      >
        <div className="flex h-9 items-center gap-1.5 border-b border-hairline bg-wash px-3" aria-hidden>
          <span className="size-2.5 rounded-full bg-[#e5e7eb]" />
          <span className="size-2.5 rounded-full bg-[#e5e7eb]" />
          <span className="size-2.5 rounded-full bg-[#e5e7eb]" />
          <span className="ml-3 rounded-md bg-surface px-2.5 py-0.5 text-[11px] text-ink-2">tracker / live</span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-[minmax(0,1fr)_190px]" aria-hidden>
          <div className="relative aspect-video bg-[#0d1424]">
            <Scene />
            <div className="absolute inset-x-0 top-0 flex items-center justify-between px-3 py-2 text-[11px] text-white">
              <span className="flex items-center gap-1.5 font-medium">
                <span className="rounded bg-[#d93b3b] px-1 py-px text-[9px] font-semibold tracking-wide">LIVE</span>
                Desk A
              </span>
              <span className="tabular text-white/70">10.0 fps</span>
            </div>
          </div>
          <div className="border-t border-hairline sm:border-t-0 sm:border-l">
            <div className="px-3.5 pt-3 pb-2">
              <div className="text-[13px] font-semibold">In view</div>
              <div className="text-[11px] text-ink-2">3 people</div>
            </div>
            <ul className="divide-y divide-hairline border-t border-hairline">
              {PEOPLE.map((p) => (
                <li key={p.label} className="flex items-center gap-2.5 px-3.5 py-2.5">
                  <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-wash text-ink-2">
                    <UserRound className="size-3.5" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-[12px] font-medium">{p.label}</span>
                    <span className="flex items-center gap-1 text-[11px] text-ink-2">
                      <span className="size-2 rounded-full" style={{ background: STATE_COLOR[p.state] }} />
                      {STATE_LABEL[p.state]}
                      <span className="tabular ml-auto">{fmtDuration(p.seconds + elapsed)}</span>
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>

      <div
        aria-hidden
        className="absolute -bottom-8 -left-6 hidden w-60 rounded-xl border border-hairline bg-surface p-3.5 shadow-float md:block"
      >
        <div className="flex items-baseline justify-between">
          <span className="text-[12px] font-medium">Person 1 · today</span>
          <span className="text-[12px] text-ink-2">
            Active <span className="font-semibold text-ink">71%</span>
          </span>
        </div>
        <div className="mt-2.5 flex h-2 gap-[2px] overflow-hidden rounded-full">
          {DAY.map((d) => (
            <span key={d.state} style={{ width: `${d.pct}%`, background: STATE_COLOR[d.state] }} />
          ))}
        </div>
        <div className="mt-2 flex justify-between text-[10px] text-ink-2">
          {DAY.map((d) => (
            <span key={d.state}>{STATE_LABEL[d.state]}</span>
          ))}
        </div>
      </div>
      <figcaption className="mt-3 text-center text-xs text-ink-2 md:text-right">Illustration of the Live page. The figures are made up.</figcaption>
    </figure>
  );
}

/** Three people at desks, drawn in flat shapes, each in the box and label the worker would draw. */
function Scene() {
  return (
    <svg viewBox="0 0 480 270" className="absolute inset-0 size-full" preserveAspectRatio="xMidYMid slice">
      <defs>
        <linearGradient id="mock-wall" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#18223a" />
          <stop offset="1" stopColor="#0f1729" />
        </linearGradient>
      </defs>
      <rect width="480" height="270" fill="url(#mock-wall)" />
      {/* windows on the back wall, and the floor */}
      {[30, 130, 330, 410].map((x) => (
        <rect key={x} x={x} y="28" width="58" height="70" rx="3" fill="#1f2b47" />
      ))}
      <rect y="196" width="480" height="74" fill="#121b30" />

      {/* Person 1 at a laptop */}
      <Person x={122} y={108} />
      <rect x="62" y="176" width="150" height="9" rx="2" fill="#33405e" />
      <path d="M100 176 l6 -24 h44 l6 24z" fill="#c9d1e3" />
      <circle cx="104" cy="172" r="5" fill="#e9c4a6" />
      <circle cx="152" cy="172" r="5" fill="#e9c4a6" />
      <Box x={78} y={78} w={92} h={112} state="working" text="Person 1 · Working" />

      {/* Person 2 holding a phone to their face */}
      <Person x={300} y={104} />
      <rect x="240" y="176" width="140" height="9" rx="2" fill="#33405e" />
      <rect x="262" y="150" width="56" height="26" rx="2" fill="#26324f" />
      <path d="M326 150 q14 -18 4 -40" stroke="#4a5677" strokeWidth="11" fill="none" strokeLinecap="round" />
      <rect x="322" y="92" width="11" height="19" rx="2.5" fill="#e8ecf5" />
      <Box x={256} y={74} w={92} h={116} state="phone" text="Person 2 · On phone" />

      {/* Person 3 standing away from the desks */}
      <g transform="translate(428 112) scale(0.78)">
        <circle cx="0" cy="0" r="15" fill="#e9c4a6" />
        <path d="M-24 104 v-62 q0 -22 24 -22 q24 0 24 22 v62z" fill="#3d4a6b" />
      </g>
      <Box x={400} y={92} w={58} h={100} state="idle" text="Person 3 · Idle" />
    </svg>
  );
}

function Person({ x, y }: { x: number; y: number }) {
  return (
    <g>
      <path d={`M${x - 34} ${y + 82} v-38 q0 -26 34 -26 q34 0 34 26 v38z`} fill="#4a5677" />
      <circle cx={x} cy={y} r="17" fill="#e9c4a6" />
      <path d={`M${x - 17} ${y - 3} q2 -17 17 -17 q15 0 17 17 q-8 -8 -17 -8 q-9 0 -17 8z`} fill="#2b2f3a" />
    </g>
  );
}

function Box({ x, y, w, h, state, text }: { x: number; y: number; w: number; h: number; state: string; text: string }) {
  const color = STATE_COLOR[state];
  const tw = text.length * 5.2 + 10;
  return (
    <g>
      <rect x={x} y={y} width={w} height={h} rx="3" fill="none" stroke={color} strokeWidth="2" />
      <rect x={x - 1} y={y - 15} width={tw} height="15" rx="2" fill={color} />
      <text x={x + 4} y={y - 4.5} fontSize="9" fontWeight="600" fill={INK} fontFamily="inherit">
        {text}
      </text>
    </g>
  );
}
