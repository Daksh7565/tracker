"use client";

// A phone camera (source type "browser"): this page sends its own device's camera to the backend, which
// passes each picture on to the worker. One for the whole dashboard, so tracking goes on across pages.
// - Start asks for the camera first, so saying no starts nothing; then it starts the session and sends.
// - Pictures: up to 10 a second, the longer side at most 960 px, JPEG quality 0.7. A new one is taken only
//   once the last has left (bufferedAmount 0), so a slow upload lowers the rate instead of adding lag.
//   Nothing is sent while the page is hidden; the worker ends the session after 10 s without pictures.
// - The screen is kept on while sending, where the browser allows it.
// - The backend closes the link when the session ends (4001), when another device takes over the camera
//   (4000), or when the camera isn't running (4409). After any other break it connects again.

import { createContext, useContext, useEffect, useState, useSyncExternalStore } from "react";

import { CAMERA_WS_URL, api } from "./api";
import { getToken } from "./auth";
import type { Camera, Session } from "./types";

export type Side = "back" | "front";

export type FeedState = {
  cameraId: string | null; // the camera this page is sending, if any
  side: Side;
  phase: "idle" | "opening" | "sending";
  error: string | null; // why sending stopped by itself; cleared by the next start
};

const IDLE: FeedState = { cameraId: null, side: "back", phase: "idle", error: null };
const MAX_SIDE = 960;
const EVERY_MS = 100;
const QUALITY = 0.7;

const CLOSED: Record<number, string | null> = {
  4001: null, // the session ended: the Live page says why
  4000: "Another device took over this camera, so this one stopped sending.",
  4409: "This camera isn't running any more.",
  4401: "Your login has ended. Log in again.",
};

/** What went wrong opening the camera, in words. */
function cameraError(e: unknown): Error {
  const name = e instanceof DOMException ? e.name : "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return new Error("The camera wasn't allowed. Allow it for this site in the browser's settings, then press Start again.");
  if (name === "NotFoundError" || name === "OverconstrainedError") return new Error("This device has no camera the browser can use.");
  if (name === "NotReadableError") return new Error("The camera is in use by another app. Close it, then press Start again.");
  return e instanceof Error ? e : new Error(String(e));
}

class CameraFeed {
  snap: FeedState = IDLE;
  private subs = new Set<() => void>();
  private stream: MediaStream | null = null;
  private video: HTMLVideoElement | null = null;
  private canvas: HTMLCanvasElement | null = null;
  private ws: WebSocket | null = null;
  private timer: number | null = null;
  private retry: number | null = null;
  private delay = 1000;
  private encoding = false;
  private wakeLock: WakeLockSentinel | null = null;
  private run = 0; // goes up on every start and stop, so callbacks from an older run do nothing

  subscribe = (fn: () => void) => {
    this.subs.add(fn);
    return () => this.subs.delete(fn);
  };

  private set(patch: Partial<FeedState>) {
    this.snap = { ...this.snap, ...patch };
    this.subs.forEach((fn) => fn());
  }

  /** Ask for the camera, start the session, then send. Throws, with nothing left running, if any step fails. */
  async start(cam: Camera): Promise<Session> {
    this.stop(null);
    const run = ++this.run;
    const side: Side = cam.source_uri === "front" ? "front" : "back";
    this.set({ cameraId: cam.id, side, phase: "opening", error: null });
    try {
      await this.openCamera(side, run);
      const session = await api<Session>(`/api/cameras/${cam.id}/start`, { method: "POST" });
      if (run === this.run) {
        this.delay = 1000;
        this.connect(run);
        void this.keepAwake();
      }
      return session;
    } catch (e) {
      if (run === this.run) this.stop(null);
      throw e;
    }
  }

  /** Stop sending. `error`: why, when it stopped by itself. */
  stop(error: string | null) {
    this.run++;
    if (this.timer !== null) window.clearInterval(this.timer);
    if (this.retry !== null) window.clearTimeout(this.retry);
    this.timer = this.retry = null;
    const ws = this.ws;
    this.ws = null;
    ws?.close(1000);
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    this.video?.remove();
    this.video = null;
    void this.wakeLock?.release().catch(() => {});
    this.wakeLock = null;
    if (this.snap.cameraId !== null || error !== this.snap.error) this.set({ cameraId: null, phase: "idle", error });
  }

  /** Back to front, or front to back. */
  async switchSide() {
    const run = this.run;
    const side: Side = this.snap.side === "back" ? "front" : "back";
    try {
      await this.openCamera(side, run);
      if (run === this.run) this.set({ side });
    } catch (e) {
      if (run === this.run) this.stop(cameraError(e).message);
    }
  }

  /** The page came back on screen: the browser let go of the screen lock while it was hidden. */
  onVisible() {
    if (document.visibilityState === "visible" && this.snap.phase !== "idle") void this.keepAwake();
  }

  private async openCamera(side: Side, run: number) {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("The camera works only on an https:// site, or on localhost.");
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: { ideal: side === "back" ? "environment" : "user" }, width: { ideal: 1280 }, height: { ideal: 720 } },
      });
    } catch (e) {
      throw cameraError(e);
    }
    if (run !== this.run) {
      stream.getTracks().forEach((t) => t.stop());
      return;
    }
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = stream;
    stream.getVideoTracks()[0]?.addEventListener("ended", () => {
      if (this.stream === stream) this.stop("The camera stopped: another app may have taken it.");
    });
    if (!this.video) {
      // Kept in the page (some phones only play a video that is), but out of sight.
      const v = document.createElement("video");
      v.muted = true;
      v.playsInline = true;
      v.setAttribute("aria-hidden", "true");
      v.style.cssText = "position:fixed;left:0;bottom:0;width:1px;height:1px;opacity:0;pointer-events:none";
      document.body.appendChild(v);
      this.video = v;
    }
    this.video.srcObject = stream;
    await this.video.play().catch(() => {});
  }

  private connect(run: number) {
    const ws = new WebSocket(CAMERA_WS_URL);
    this.ws = ws;
    ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token: getToken(), camera_id: this.snap.cameraId }));
    ws.onmessage = (e) => {
      if (typeof e.data !== "string" || run !== this.run) return;
      if (JSON.parse(e.data).type === "ready") {
        this.delay = 1000;
        this.set({ phase: "sending" });
        if (this.timer === null) this.timer = window.setInterval(() => this.capture(run), EVERY_MS);
      }
    };
    ws.onclose = (e) => {
      if (this.ws !== ws || run !== this.run) return;
      this.ws = null;
      if (e.code in CLOSED) {
        this.stop(CLOSED[e.code]);
        return;
      }
      this.set({ phase: "opening" }); // a network break: try again, a little later each time
      this.retry = window.setTimeout(() => this.connect(run), this.delay);
      this.delay = Math.min(this.delay * 2, 5000);
    };
  }

  private capture(run: number) {
    const ws = this.ws;
    const v = this.video;
    if (run !== this.run || !ws || ws.readyState !== WebSocket.OPEN || ws.bufferedAmount > 0 || this.encoding) return;
    if (!v || v.readyState < 2 || !v.videoWidth || document.visibilityState !== "visible") return;
    const s = Math.min(1, MAX_SIDE / Math.max(v.videoWidth, v.videoHeight));
    const w = Math.round(v.videoWidth * s);
    const h = Math.round(v.videoHeight * s);
    const c = (this.canvas ??= document.createElement("canvas"));
    if (c.width !== w) c.width = w;
    if (c.height !== h) c.height = h;
    c.getContext("2d")?.drawImage(v, 0, 0, w, h);
    this.encoding = true;
    c.toBlob(
      (blob) => {
        this.encoding = false;
        if (blob && run === this.run && this.ws === ws && ws.readyState === WebSocket.OPEN) ws.send(blob);
      },
      "image/jpeg",
      QUALITY,
    );
  }

  private async keepAwake() {
    try {
      this.wakeLock = (await navigator.wakeLock?.request("screen")) ?? null;
    } catch {
      // not allowed here (battery saver, an older browser): the page still works
    }
  }
}

const FeedContext = createContext<CameraFeed | null>(null);

export function CameraFeedProvider({ children }: { children: React.ReactNode }) {
  const [feed] = useState(() => new CameraFeed());
  useEffect(() => {
    const onVisible = () => feed.onVisible();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      feed.stop(null);
    };
  }, [feed]);
  return <FeedContext.Provider value={feed}>{children}</FeedContext.Provider>;
}

/** What this page is sending, and the controls. */
export function useCameraFeed(): [FeedState, CameraFeed] {
  const feed = useContext(FeedContext);
  if (!feed) throw new Error("useCameraFeed needs <CameraFeedProvider>");
  const snap = useSyncExternalStore(
    feed.subscribe,
    () => feed.snap,
    () => IDLE,
  );
  return [snap, feed];
}
