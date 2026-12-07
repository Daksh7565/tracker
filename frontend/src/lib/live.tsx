"use client";

// The live link to the backend (/ws/live): worker and session status, the people in view once a
// second, and preview frames about 10 a second. One connection for the whole dashboard; it reconnects
// by itself. Frames are kept apart from the rest so a new frame only re-renders the preview.
// Frames come only while a page that shows them (Live) is on screen: the server pays for every one sent.

import { createContext, useContext, useEffect, useState, useSyncExternalStore } from "react";

import { WS_URL } from "./api";
import { clearSession } from "./auth";
import type { LiveState, Status } from "./types";

export type LiveSnapshot = {
  link: "connecting" | "open" | "closed";
  status: Status | null;
  live: LiveState | null;
  liveAt: number; // when `live` arrived (ms), so timers can count on between messages
};

const EMPTY: LiveSnapshot = { link: "connecting", status: null, live: null, liveAt: 0 };

class LiveStore {
  snap: LiveSnapshot = EMPTY;
  frame: string | null = null;
  private oldFrame: string | null = null;
  private subs = new Set<() => void>();
  private frameSubs = new Set<() => void>();
  private ws: WebSocket | null = null;
  private retry: ReturnType<typeof setTimeout> | null = null;
  private delay = 1000;
  private closed = false;
  private frameWanters = 0; // pages on screen that show the preview

  constructor(private token: string) {}

  start() {
    this.closed = false;
    this.connect();
  }

  stop() {
    this.closed = true;
    if (this.retry) clearTimeout(this.retry);
    this.ws?.close();
    this.setFrame(null);
  }

  subscribe = (fn: () => void) => {
    this.subs.add(fn);
    return () => this.subs.delete(fn);
  };

  subscribeFrame = (fn: () => void) => {
    this.frameSubs.add(fn);
    return () => this.frameSubs.delete(fn);
  };

  /** Ask for preview frames; call what it returns when they are no longer shown. */
  wantFrames = () => {
    if (++this.frameWanters === 1) this.sendFrames();
    let done = false;
    return () => {
      if (done) return;
      done = true;
      if (--this.frameWanters === 0) {
        this.sendFrames();
        this.setFrame(null);
      }
    };
  };

  private sendFrames() {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: "frames", on: this.frameWanters > 0 }));
  }

  private set(patch: Partial<LiveSnapshot>) {
    this.snap = { ...this.snap, ...patch };
    this.subs.forEach((fn) => fn());
  }

  private setFrame(url: string | null) {
    if (this.oldFrame) URL.revokeObjectURL(this.oldFrame); // two back: the <img> has moved on from it
    this.oldFrame = this.frame;
    this.frame = url;
    this.frameSubs.forEach((fn) => fn());
  }

  private connect() {
    this.set({ link: "connecting" });
    const ws = new WebSocket(WS_URL);
    ws.binaryType = "blob";
    this.ws = ws;
    ws.onopen = () => {
      ws.send(JSON.stringify({ type: "auth", token: this.token }));
      if (this.frameWanters > 0) this.sendFrames(); // the server starts with frames off
    };
    ws.onmessage = (e) => {
      if (typeof e.data !== "string") {
        if (this.snap.status?.session && this.frameWanters > 0) this.setFrame(URL.createObjectURL(e.data as Blob));
        return;
      }
      const m = JSON.parse(e.data);
      if (m.type === "status") {
        const status: Status = { worker: m.worker, session: m.session, last_devices: m.last_devices ?? null };
        const sessionGone = !status.session || status.session.id !== this.snap.status?.session?.id;
        this.delay = 1000;
        this.set({ link: "open", status, ...(sessionGone ? { live: null } : {}) });
        if (sessionGone && this.frame) this.setFrame(null);
      } else if (m.type === "live_state" && m.session_id === this.snap.status?.session?.id) {
        this.set({ live: m as LiveState, liveAt: Date.now() });
      }
    };
    ws.onclose = (e) => {
      if (this.ws !== ws) return;
      this.ws = null;
      if (e.code === 4401) {
        clearSession(); // the backend no longer accepts this login
        return;
      }
      this.set({ link: "closed", live: null });
      if (!this.closed) {
        this.retry = setTimeout(() => this.connect(), this.delay);
        this.delay = Math.min(this.delay * 2, 10_000);
      }
    };
  }
}

const LiveContext = createContext<LiveStore | null>(null);

export function LiveProvider({ token, children }: { token: string; children: React.ReactNode }) {
  const [store] = useState(() => new LiveStore(token));
  useEffect(() => {
    store.start();
    return () => store.stop();
  }, [store]);
  return <LiveContext.Provider value={store}>{children}</LiveContext.Provider>;
}

function useStore(): LiveStore {
  const store = useContext(LiveContext);
  if (!store) throw new Error("useLive needs <LiveProvider>");
  return store;
}

export function useLive(): LiveSnapshot {
  const store = useStore();
  return useSyncExternalStore(
    store.subscribe,
    () => store.snap,
    () => EMPTY,
  );
}

/** The newest preview frame. Frames are asked for while the calling page is on screen, and not when
 *  the tab is hidden or the phone is locked. */
export function useFrame(): string | null {
  const store = useStore();
  useEffect(() => {
    let release: (() => void) | null = null;
    const update = () => {
      if (document.visibilityState === "visible") release ??= store.wantFrames();
      else if (release) {
        release();
        release = null;
      }
    };
    update();
    document.addEventListener("visibilitychange", update);
    return () => {
      document.removeEventListener("visibilitychange", update);
      release?.();
    };
  }, [store]);
  return useSyncExternalStore(
    store.subscribeFrame,
    () => store.frame,
    () => null,
  );
}
