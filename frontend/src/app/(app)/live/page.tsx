"use client";

import { Play, Square, Video } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR from "swr";

import { Avatar } from "@/components/Avatar";
import { Button, Card, CardHeader, Empty, ErrorNote, PageTitle, Spinner, StateBadge, cx } from "@/components/ui";
import { api } from "@/lib/api";
import { useNow } from "@/lib/clock";
import { fmtDuration } from "@/lib/format";
import { useFrame, useLive } from "@/lib/live";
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
        <Preview session={session} last={last.data?.[0] ?? null} />
        <InView />
      </div>
    </>
  );
}

function CameraList({ cameras, error }: { cameras?: Camera[]; error?: unknown }) {
  const { status } = useLive();
  const workerOn = !!status?.worker.connected;
  const running = status?.session ?? null;
  const [loop, setLoop] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);

  async function act(cam: Camera, what: "start" | "stop") {
    setBusy(cam.id);
    setActionError(null);
    try {
      await api(`/api/cameras/${cam.id}/${what}`, { method: "POST", body: what === "start" ? { loop } : undefined });
    } catch (e) {
      setActionError(e);
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card className="self-start">
      <CardHeader
        title="Cameras"
        right={
          <Link href="/cameras/" className="text-sm text-ink-2 underline-offset-2 hover:text-ink hover:underline">
            Manage
          </Link>
        }
      />
      {!cameras && !error && <div className="px-5"><Spinner /></div>}
      <ErrorNote error={error} className="mx-5 mb-4" />
      {cameras && cameras.length === 0 && (
        <Empty title="No cameras yet">
          <Link href="/cameras/" className="underline">
            Add a camera
          </Link>{" "}
          to start tracking.
        </Empty>
      )}
      {cameras && cameras.length > 0 && (
        <ul className="divide-y divide-hairline border-t border-hairline">
          {cameras.map((c) => {
            const isRunning = running?.camera_id === c.id;
            return (
              <li key={c.id} className={cx("flex items-center gap-3 px-5 py-3", isRunning && "bg-wash")}>
                <Video className="size-4 shrink-0 text-ink-2" aria-hidden />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-medium">{c.name}</div>
                  <div className="truncate text-xs text-ink-2" title={c.source_uri}>
                    {c.source_uri}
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
      <div className="border-t border-hairline px-5 py-3">
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={loop} onChange={(e) => setLoop(e.target.checked)} className="size-4" />
          Replay the video when it ends
        </label>
        {!workerOn && status && (
          <p className="mt-2 text-xs text-ink-2">The worker isn&apos;t connected. Start it on Colab or the laptop first.</p>
        )}
        <ErrorNote error={actionError} className="mt-3" />
      </div>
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

function Preview({ session, last }: { session: Session | null; last: Session | null }) {
  const frame = useFrame();
  const { live } = useLive();
  const now = useNow();
  const elapsed = session ? (now - Date.parse(session.started_at)) / 1000 : 0;
  return (
    <Card className="self-start overflow-hidden">
      <div className="relative aspect-video bg-[#111]">
        {session && frame && (
          // Blob URLs of the worker's JPEG frames; next/image has nothing to optimise here.
          // eslint-disable-next-line @next/next/no-img-element
          <img src={frame} alt={`Live view of ${session.camera_name}`} className="absolute inset-0 size-full object-contain" />
        )}
        {session && !frame && (
          <div className="absolute inset-0 flex items-center justify-center text-sm text-white/70">
            {session.status === "starting" ? "Starting: opening the video…" : "Waiting for the first frame…"}
          </div>
        )}
        {!session && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 px-6 text-center text-white/80">
            <p className="font-medium">Nothing is being tracked</p>
            <p className="text-sm text-white/60">Pick a camera and press Start.</p>
          </div>
        )}
        {session && (
          <div className="absolute inset-x-0 top-0 flex items-center justify-between bg-gradient-to-b from-black/60 to-transparent px-4 py-3 text-sm text-white">
            <span className="font-medium">{session.camera_name}</span>
            <span className="tabular text-white/80">
              {session.status === "running" ? fmtDuration(elapsed) : "starting"}
              {live?.fps ? ` · ${live.fps.toFixed(1)} fps` : ""}
            </span>
          </div>
        )}
      </div>
      {!session && last?.ended_at && (
        <div className="border-t border-hairline px-5 py-3 text-sm text-ink-2">
          Last run: <span className="font-medium text-ink">{last.camera_name}</span>{" "}
          {END_TEXT[last.end_reason ?? ""] ?? "ended"}
          {last.error ? `: ${last.error}` : "."}
        </div>
      )}
    </Card>
  );
}

function InView() {
  const { live, liveAt, status } = useLive();
  const now = useNow();
  const people = [...(live?.people ?? [])].sort((a, b) => sortKey(a).localeCompare(sortKey(b), undefined, { numeric: true }));
  return (
    <Card className="self-start">
      <CardHeader title="In view" sub={status?.session ? `${people.length} ${people.length === 1 ? "person" : "people"}` : undefined} />
      {!status?.session && <Empty title="No camera running" />}
      {status?.session && people.length === 0 && <Empty title="Nobody in view yet" />}
      {people.length > 0 && (
        <ul className="divide-y divide-hairline border-t border-hairline">
          {people.map((p) => {
            const secs = p.seconds == null ? null : p.seconds + Math.max(0, now - liveAt) / 1000;
            return (
              <li key={p.track} className="flex items-center gap-3 px-5 py-3">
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
