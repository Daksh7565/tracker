"use client";

// The live link to the backend (/ws/live): worker and session status, the people in view once a
// second, and preview frames about 10 a second. One connection for the whole dashboard; it reconnects
// by itself. Frames are kept apart from the rest so a new frame only re-renders the preview.
// Frames come only while a page that shows them (Live) is on screen: the server pays for every one sent.

import { createContext, useContext, useEffect, useState, useSyncExternalStore } from "react";

import { WS_URL } from "./api";
import { clearSession } from "./auth";
import type { LivePerson, LiveState, Status } from "./types";

/** One line of the Live page's activity feed, worked out here from successive live messages. */
export type FeedEvent = {
  id: number;
  at: number; // ms
  track: number;
  who: string; // "Person 3", or "Track 7" before the face check decides
  personId: string | null;
  kind: "enter" | "state" | "named" | "hidden" | "back" | "leave";
  state: string | null;
};

const FEED_MAX = 40;

function who(p: LivePerson): string {
  return p.label ?? `Track ${p.track}`;
}

/** What changed between two live messages, oldest first. */
export function diffPeople(before: Map<number, LivePerson>, now: LivePerson[], at: number, nextId: () => number): FeedEvent[] {
  const out: FeedEvent[] = [];
  const ev = (p: LivePerson, kind: FeedEvent["kind"], state: string | null = p.state) =>
    out.push({ id: nextId(), at, track: p.track, who: who(p), personId: p.person_id, kind, state });
  const seen = new Set<number>();
  for (const p of now) {
    seen.add(p.track);
    const old = before.get(p.track);
    if (!old) {
      ev(p, "enter");
      continue;
    }
    if (!old.label && p.label) ev(p, "named");
    if (p.state && p.state !== old.state) ev(p, "state");
    if (old.visible && !p.visible) ev(p, "hidden");
    else if (!old.visible && p.visible) ev(p, "back");
  }
  for (const [track, old] of before) if (!seen.has(track)) ev(old, "leave", null);
  return out;
}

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
  feed: FeedEvent[] = []; // newest first
  private feedSubs = new Set<() => void>();
  private feedPeople = new Map<number, LivePerson>();
  private feedSession: string | null = null;
  private feedId = 0;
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

  subscribeFeed = (fn: () => void) => {
    this.feedSubs.add(fn);
    return () => this.feedSubs.delete(fn);
  };

  private updateFeed(live: LiveState) {
    if (live.session_id !== this.feedSession) {
      this.feedSession = live.session_id;
      this.feedPeople = new Map();
      this.feed = [];
    }
    const at = Date.parse(live.t) || Date.now();
    const events = diffPeople(this.feedPeople, live.people, at, () => ++this.feedId);
    this.feedPeople = new Map(live.people.map((p) => [p.track, p]));
    if (events.length === 0) return;
    this.feed = [...events.reverse(), ...this.feed].slice(0, FEED_MAX);
    this.feedSubs.forEach((fn) => fn());
  }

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
        if (sessionGone && this.feed.length > 0) {
          this.feed = [];
          this.feedPeople = new Map();
          this.feedSession = null;
          this.feedSubs.forEach((fn) => fn());
        }
      } else if (m.type === "live_state" && m.session_id === this.snap.status?.session?.id) {
        this.set({ live: m as LiveState, liveAt: Date.now() });
        this.updateFeed(m as LiveState);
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

/** The running session's activity feed, newest first: who came into view, changed state, left. */
export function useFeed(): FeedEvent[] {
  const store = useStore();
  return useSyncExternalStore(
    store.subscribeFeed,
    () => store.feed,
    () => NO_EVENTS,
  );
}

const NO_EVENTS: FeedEvent[] = [];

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
