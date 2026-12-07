"use client";

import { Play, ScanEye, Smartphone, Square, SwitchCamera, Timer, Video } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR from "swr";

import { Avatar } from "@/components/Avatar";
import { Button, Card, CardHeader, Empty, ErrorNote, Loading, PageTitle, Pill, Skeleton, StateBadge, cx } from "@/components/ui";
import { api } from "@/lib/api";
import { kindOf, sourceText } from "@/lib/cameraKinds";
import { useCameraFeed } from "@/lib/cameraFeed";
import { useNow } from "@/lib/clock";
import { browserTz, fmtDuration, fmtTime } from "@/lib/format";
import { useFrame, useLive } from "@/lib/live";
import { useToast } from "@/lib/toast";
import type { Camera, LivePerson, Session } from "@/lib/types";

export default function LivePage() {
  const { status } = useLive();
  const session = status?.session ?? null;
  const cameras = useSWR<Camera[]>("/api/cameras");
  const last = useSWR<Session[]>("/api/sessions?limit=1");
  const { mutate: refreshCameras } = cameras;
  const { mutate: refreshLast } = last;

  // The running camera and the last session change with the live status, not on a timer.
  useEffect(() => {
    refreshCameras();
    refreshLast();
  }, [session?.id, session?.status, refreshCameras, refreshLast]);

  return (
    <>
      <PageTitle title="Live" sub="One camera is tracked at a time. Starting another stops the one running." />
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[300px_minmax(0,1fr)_320px]">
        <CameraList cameras={cameras.data} error={cameras.error} />
        <Preview
          session={session}
          live={!!session && cameras.data?.find((c) => c.id === session.camera_id)?.source_type !== "file"}
          last={last.data?.[0] ?? null}
        />
        <InView />
      </div>
    </>
  );
}

function CameraList({ cameras, error }: { cameras?: Camera[]; error?: unknown }) {
  const { status } = useLive();
  const toast = useToast();
  const workerOn = !!status?.worker.connected;
  const running = status?.session ?? null;
  const [loop, setLoop] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [feed, feeder] = useCameraFeed();

  async function act(cam: Camera, what: "start" | "stop") {
    setBusy(cam.id);
    setActionError(null);
    try {
      if (what === "start" && cam.source_type === "browser") {
        await feeder.start(cam); // asks for this device's camera, then starts the session and sends
      } else {
        const body = what === "start" ? { loop: cam.source_type === "file" && loop } : undefined;
        await api(`/api/cameras/${cam.id}/${what}`, { method: "POST", body });
        if (what === "stop" && feed.cameraId === cam.id) feeder.stop(null);
      }
      if (what === "stop") toast({ tone: "success", title: `Stopped ${cam.name}` });
      else toast({ tone: "success", title: running ? `Switching to ${cam.name}` : `Starting ${cam.name}` });
    } catch (e) {
      setActionError(e);
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card className="self-start overflow-hidden">
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            Cameras {cameras && <Pill>{cameras.length}</Pill>}
          </span>
        }
        right={
          <Link href="/cameras/" className="text-sm font-medium text-brand hover:underline">
            Manage
          </Link>
        }
      />
      {!cameras && !error && (
        <Loading className="space-y-3 border-t border-hairline p-4">
          {[0, 1, 2].map((i) => (
            <div key={i} className="flex items-center gap-3">
              <Skeleton className="size-9 rounded-lg" />
              <div className="flex-1 space-y-1.5">
                <Skeleton className="h-3.5 w-24" />
                <Skeleton className="h-3 w-36" />
              </div>
              <Skeleton className="h-8 w-16" />
            </div>
          ))}
        </Loading>
      )}
      <ErrorNote error={error} className="mx-5 mb-4" />
      {cameras && cameras.length === 0 && (
        <Empty icon={Video} title="No cameras yet">
          <Link href="/cameras/" className="font-medium text-brand underline-offset-2 hover:underline">
            Add a camera
          </Link>{" "}
          to start tracking.
        </Empty>
      )}
      {cameras && cameras.length > 0 && (
        <ul className="divide-y divide-hairline border-t border-hairline">
          {cameras.map((c) => {
            const isRunning = running?.camera_id === c.id;
            const Icon = kindOf(c.source_type).icon;
            return (
              <li key={c.id} className={cx("flex items-center gap-3 px-4 py-3", isRunning && "bg-brand-soft/50")}>
                <span
                  className={cx(
                    "flex size-9 shrink-0 items-center justify-center rounded-lg",
                    isRunning ? "bg-brand text-white" : "bg-wash text-ink-2",
                  )}
                >
                  <Icon className="size-4" aria-hidden />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-medium">{c.name}</div>
                  <div className="truncate text-xs text-ink-2" title={c.source_uri}>
                    {sourceText(c)}
                  </div>
                </div>
                {isRunning ? (
                  <Button size="sm" variant="danger" busy={busy === c.id} onClick={() => act(c, "stop")}>
                    <Square className="size-3.5" aria-hidden /> Stop
                  </Button>
                ) : (
                  <Button
                    size="sm"
                    variant={running ? "secondary" : "primary"}
                    busy={busy === c.id}
                    disabled={!workerOn || busy !== null}
                    title={workerOn ? undefined : "Start the worker first (Colab or the laptop)"}
                    onClick={() => act(c, "start")}
                  >
                    <Play className="size-3.5" aria-hidden /> {running ? "Switch" : "Start"}
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {(cameras?.some((c) => c.source_type === "file") || (!workerOn && status) || !!actionError || !!feed.error) && (
        <div className="space-y-2 border-t border-hairline px-4 py-3">
          {cameras?.some((c) => c.source_type === "file") && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={loop} onChange={(e) => setLoop(e.target.checked)} className="size-4 accent-[#5b45e0]" />
              Replay video files when they end
            </label>
          )}
          {!workerOn && status && <p className="text-xs text-ink-2">The worker isn&apos;t connected. Start it on Colab or the laptop first.</p>}
          <ErrorNote error={actionError ?? feed.error} />
        </div>
      )}
    </Card>
  );
}

const END_TEXT: Record<string, string> = {
  stopped: "was stopped",
  switched: "was stopped for another camera",
  video_ended: "finished: the video ended",
  worker_lost: "ended: the worker stopped answering",
  error: "ended with an error",
};

function Preview({ session, live: isLive, last }: { session: Session | null; live: boolean; last: Session | null }) {
  const frame = useFrame();
  const { live } = useLive();
  const now = useNow();
  const elapsed = session ? (now - Date.parse(session.started_at)) / 1000 : 0;
  const running = session?.status === "running";
  return (
    <Card className="self-start overflow-hidden">
      <div className="flex min-h-14 items-center justify-between gap-3 px-4 py-2.5">
        {session ? (
          <>
            <div className="flex min-w-0 items-center gap-2">
              {isLive && <span className="rounded bg-[#d93b3b] px-1.5 py-0.5 text-[11px] font-semibold tracking-wide text-white">LIVE</span>}
              <span className="truncate font-semibold">{session.camera_name}</span>
              <Pill tone={running ? "good" : "neutral"} dot={running ? "#0aac23" : "#9ba6bb"}>
                {running ? "Tracking" : "Starting"}
              </Pill>
            </div>
            <div className="flex shrink-0 items-center gap-3 text-sm text-ink-2 tabular">
              {running && (
                <span className="inline-flex items-center gap-1">
                  <Timer className="size-4" aria-hidden />
                  {fmtDuration(elapsed)}
                </span>
              )}
              {live?.fps ? <span>{live.fps.toFixed(1)} fps</span> : null}
            </div>
          </>
        ) : (
          <div>
            <h2 className="text-[15px] font-semibold">Preview</h2>
            <p className="text-sm text-ink-2">The picture the worker sees, with its boxes.</p>
          </div>
        )}
      </div>
      <div className="relative aspect-video bg-[#0d1424]">
        {session && frame && (
          // Blob URLs of the worker's JPEG frames; next/image has nothing to optimise here.
          // eslint-disable-next-line @next/next/no-img-element
          <img src={frame} alt={`Live view of ${session.camera_name}`} className="absolute inset-0 size-full object-contain" />
        )}
        {session && !frame && (
          <div className="absolute inset-0 flex items-center justify-center gap-2 text-sm text-white/70">
            <span className="size-2 animate-pulse rounded-full bg-white/60 motion-reduce:animate-none" aria-hidden />
            {session.status === "starting" ? `Starting: opening the ${isLive ? "camera" : "video"}…` : "Waiting for the first frame…"}
          </div>
        )}
        {!session && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 px-6 text-center text-white/80">
            <span className="mb-2 flex size-11 items-center justify-center rounded-full bg-white/10">
              <ScanEye className="size-5" aria-hidden />
            </span>
            <p className="font-medium">Nothing is being tracked</p>
            <p className="text-sm text-white/60">Pick a camera and press Start.</p>
          </div>
        )}
      </div>
      {session && <Sending cameraId={session.camera_id} />}
      {session && (session.worker_id || running) && (
        <div className="border-t border-hairline px-4 py-3 text-sm text-ink-2">
          Started {fmtTime(session.started_at, browserTz())}
          {session.worker_id && (
            <>
              {" "}
              on <span className="font-medium text-ink">{session.worker_id}</span>
              {session.worker_device ? ` (${session.worker_device})` : ""}
            </>
          )}
          .
        </div>
      )}
      {!session && last?.ended_at && (
        <div className="border-t border-hairline px-4 py-3 text-sm text-ink-2">
          Last run: <span className="font-medium text-ink">{last.camera_name}</span>{" "}
          {END_TEXT[last.end_reason ?? ""] ?? "ended"}
          {last.error ? `: ${last.error.replace(/[.\s]+$/, "")}.` : "."}
          {last.worker_id && (
            <span>
              {" "}
              Ran on <span className="font-medium text-ink">{last.worker_id}</span>
              {last.worker_device ? ` (${last.worker_device})` : ""}.
            </span>
          )}
        </div>
      )}
    </Card>
  );
}

/** This device is the camera: what it sends, and a button to use its other camera. */
function Sending({ cameraId }: { cameraId: string }) {
  const [feed, feeder] = useCameraFeed();
  if (feed.cameraId !== cameraId) return null;
  const other = feed.side === "back" ? "front" : "back";
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-t border-hairline bg-brand-soft/40 px-4 py-2.5 text-sm">
      <span className="flex min-w-0 items-start gap-2" role="status">
        <Smartphone className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden />
        <span>
          {feed.phase === "sending" ? `This device is sending its ${feed.side} camera.` : "Connecting this device's camera…"} Keep this page
          open, with the screen on.
        </span>
      </span>
      <Button size="sm" variant="secondary" onClick={() => feeder.switchSide()}>
        <SwitchCamera className="size-3.5" aria-hidden /> Use {other} camera
      </Button>
    </div>
  );
}

function InView() {
  const { live, liveAt, status } = useLive();
  const now = useNow();
  const people = [...(live?.people ?? [])].sort((a, b) => sortKey(a).localeCompare(sortKey(b), undefined, { numeric: true }));
  return (
    <Card className="self-start overflow-hidden">
      <CardHeader title="In view" sub={status?.session ? `${people.length} ${people.length === 1 ? "person" : "people"}` : undefined} />
      {!status?.session && <Empty icon={ScanEye} title="No camera running" />}
      {status?.session && people.length === 0 && <Empty title="Nobody in view yet" />}
      {people.length > 0 && (
        <ul className="divide-y divide-hairline border-t border-hairline">
          {people.map((p) => {
            const secs = p.seconds == null ? null : p.seconds + Math.max(0, now - liveAt) / 1000;
            return (
              <li key={p.track} className={cx("flex items-center gap-3 px-4 py-3", !p.visible && "opacity-60")}>
                <Avatar personId={p.person_id} label={p.label ?? `${p.track}`} size={36} />
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-medium break-words">{p.label ?? (p.status === "pending" ? "Checking…" : "Not recognised yet")}</div>
                  <div className="text-xs text-ink-2">
                    Track {p.track}
                    {!p.visible && " · out of sight"}
                  </div>
                </div>
                <StateBadge state={p.state} since={secs == null ? undefined : fmtDuration(secs)} className="text-xs" />
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

function sortKey(p: LivePerson): string {
  return p.label ? `0 ${p.label}` : `1 ${p.track}`;
}
