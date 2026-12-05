"use client";

// The login token, kept in localStorage so one login lasts its 12 hours across tabs and restarts
// (decided for step 7). Components read it with useToken(); it is undefined until the browser has
// rendered (the static build has no way to know), then the token or null.

import { useSyncExternalStore } from "react";

const KEY = "tracker.auth";
const listeners = new Set<() => void>();
let expiryTimer: ReturnType<typeof setTimeout> | null = null;

type Saved = { token: string; expiresAt: number; email: string };

function read(): Saved | null {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const saved = JSON.parse(raw) as Saved;
    return saved.token && Date.now() < saved.expiresAt ? saved : null;
  } catch {
    return null;
  }
}

function emit() {
  listeners.forEach((fn) => fn());
}

function scheduleExpiry() {
  if (expiryTimer) clearTimeout(expiryTimer);
  const saved = read();
  if (saved) expiryTimer = setTimeout(emit, Math.min(saved.expiresAt - Date.now() + 50, 2 ** 31 - 1));
}

function subscribe(fn: () => void) {
  listeners.add(fn);
  const onStorage = (e: StorageEvent) => {
    if (e.key === KEY) {
      scheduleExpiry();
      fn();
    }
  };
  window.addEventListener("storage", onStorage);
  scheduleExpiry();
  return () => {
    listeners.delete(fn);
    window.removeEventListener("storage", onStorage);
  };
}

export function getToken(): string | null {
  return typeof window === "undefined" ? null : (read()?.token ?? null);
}

export function getEmail(): string | null {
  return typeof window === "undefined" ? null : (read()?.email ?? null);
}

export function saveSession(token: string, expiresInSeconds: number, email: string) {
  // A minute early, so a request never goes out with a token about to expire.
  const expiresAt = Date.now() + expiresInSeconds * 1000 - 60_000;
  localStorage.setItem(KEY, JSON.stringify({ token, expiresAt, email } satisfies Saved));
  scheduleExpiry();
  emit();
}

export function clearSession() {
  localStorage.removeItem(KEY);
  emit();
}

export function useToken(): string | null | undefined {
  return useSyncExternalStore(subscribe, getToken, () => undefined);
}
