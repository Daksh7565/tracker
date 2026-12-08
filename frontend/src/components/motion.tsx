"use client";

// Small motion helpers for the livelier pages (Open.md task 4). Everything respects the device's
// "reduce motion" setting: CSS animations go through Tailwind's motion-safe: variant, and the
// count-up below shows the final number at once.

import { useEffect, useRef, useState, useSyncExternalStore } from "react";

const QUERY = "(prefers-reduced-motion: reduce)";

function subscribe(fn: () => void) {
  const mq = window.matchMedia(QUERY);
  mq.addEventListener("change", fn);
  return () => mq.removeEventListener("change", fn);
}

export function useReducedMotion(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => window.matchMedia(QUERY).matches,
    () => true, // server render: no motion
  );
}

/**
 * A number that counts to its value: from 0 when it first appears, then from the old value to the new
 * one when it changes. The text is always the formatted number, so tests and screen readers that wait
 * a moment read the real value.
 */
export function CountUp({
  value,
  format,
  duration = 700,
  className,
}: {
  value: number;
  format: (v: number) => string;
  duration?: number;
  className?: string;
}) {
  const reduced = useReducedMotion();
  const [shown, setShown] = useState(reduced ? value : 0);
  const from = useRef(reduced ? value : 0);

  useEffect(() => {
    if (reduced) {
      from.current = value;
      setShown(value);
      return;
    }
    const start = from.current;
    if (start === value) return;
    const t0 = performance.now();
    let frame = requestAnimationFrame(function step(now) {
      const k = Math.min(1, (now - t0) / duration);
      const eased = 1 - (1 - k) ** 3;
      const v = start + (value - start) * eased;
      from.current = v;
      setShown(k < 1 ? v : value);
      if (k < 1) frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [value, duration, reduced]);

  return <span className={className}>{format(shown)}</span>;
}

/** Inline style that starts an element's entrance animation a little after the one before it. */
export function stagger(i: number, step = 45, max = 12): React.CSSProperties {
  return { animationDelay: `${Math.min(i, max) * step}ms` };
}
