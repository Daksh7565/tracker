"use client";

import {
  ArrowRightLeft,
  Eye,
  EyeOff,
  LogIn,
  LogOut,
  Play,
  ScanEye,
  ScanFace,
  Smartphone,
  Square,
  SwitchCamera,
  Timer,
  Users,
  Video,
  X,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR from "swr";

import { Avatar } from "@/components/Avatar";
import { CountUp, stagger } from "@/components/motion";
import { Button, Card, CardHeader, Empty, ErrorNote, Loading, PageTitle, Pill, Skeleton, StateChip, cx } from "@/components/ui";
import { api } from "@/lib/api";
import { kindOf, sourceText } from "@/lib/cameraKinds";
import { useCameraFeed } from "@/lib/cameraFeed";
import { useNow } from "@/lib/clock";
import { browserTz, fmtDuration, fmtTime } from "@/lib/format";
import { type FeedEvent, useFeed, useFrame, useLive } from "@/lib/live";
import { STATE_COLOR, STATE_LABEL, STATE_SOFT } from "@/lib/states";
import { useToast } from "@/lib/toast";
import type { Camera, LivePerson, Session } from "@/lib/types";

// The states a person in view can be in; "away" only exists once they have left.
const LIVE_STATES = ["working", "phone", "idle"] as const;
type Filter = (typeof LIVE_STATES)[number] | "hidden" | null;

export default function LivePage() {
  const { status } = useLive();
  const session = status?.session ?? null;
  const cameras = useSWR<Camera[]>("/api/cameras");
  const last = useSWR<Session[]>("/api/sessions?limit=1");
  const { mutate: refreshCameras } = cameras;
  const { mutate: refreshLast } = last;
  const [selected, setSelected] = useState<number | null>(null); // a track picked in "In view"

  // The running camera and the last session change with the live status, not on a timer.
  useEffect(() => {
    refreshCameras();
    refreshLast();
  }, [session?.id, session?.status, refreshCameras, refreshLast]);

  return (
    <>
      <PageTitle title="Live" sub="One camera is tracked at a time. Starting another stops the one running." />
      {/* Wide screens: cameras | preview over activity | in view. A phone stacks them in this order,
          so "In view" comes right after the preview. */}
      <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[280px_minmax(0,1fr)_340px]">
        <div className="xl:row-span-2">
          <CameraList cameras={cameras.data} error={cameras.error} />
        </div>
        <div className="min-w-0">
          <ControlRoom
            session={session}
            live={!!session && cameras.data?.find((c) => c.id === session.camera_id)?.source_type !== "file"}
            last={last.data?.[0] ?? null}
          />
        </div>
        <div className="xl:row-span-2">
          <InView selected={selected} onSelect={setSelected} />
        </div>
        {session && (
          <div className="min-w-0 xl:col-start-2">
            <Activity selected={selected} onClear={() => setSelected(null)} />
          </div>
        )}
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
    <Card className="self-start overflow-hidden motion-safe:animate-rise">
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
          {cameras.map((c, i) => {
            const isRunning = running?.camera_id === c.id;
            const Icon = kindOf(c.source_type).icon;
            return (
              <li
                key={c.id}
                style={stagger(i)}
                className={cx(
                  "relative flex items-center gap-3 px-4 py-3 transition-colors motion-safe:animate-rise",
                  isRunning ? "bg-brand-soft/60" : "hover:bg-wash/60",
                )}
              >
                {isRunning && <span aria-hidden className="absolute inset-y-2 left-0 w-1 rounded-r bg-brand" />}
                <span
                  className={cx(
                    "relative flex size-9 shrink-0 items-center justify-center rounded-lg transition-colors",
                    isRunning ? "bg-brand text-white shadow-[0_6px_16px_-6px_rgba(91,69,224,0.7)]" : "bg-wash text-ink-2",
                  )}
                >
                  <Icon className="size-4" aria-hidden />
                  {isRunning && <Ping className="absolute -top-0.5 -right-0.5" color="#0aac23" />}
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

/** A dot with a ring that keeps rippling out of it: "this is live". A still dot when motion is off. */
function Ping({ color, className }: { color: string; className?: string }) {
  return (
    <span aria-hidden className={cx("relative flex size-2.5", className)}>
      <span className="absolute inline-flex size-full rounded-full opacity-70 motion-safe:animate-ping" style={{ background: color }} />
      <span className="relative inline-flex size-2.5 rounded-full ring-2 ring-white/80" style={{ background: color }} />
    </span>
  );
}

const END_TEXT: Record<string, string> = {
  stopped: "was stopped",
  switched: "was stopped for another camera",
  video_ended: "finished: the video ended",
  worker_lost: "ended: the worker stopped answering",
  error: "ended with an error",
};

/** The preview in a dark frame, with the session's state at a glance underneath. */
function ControlRoom({ session, live: isLive, last }: { session: Session | null; live: boolean; last: Session | null }) {
  const frame = useFrame();
  const { live } = useLive();
  const now = useNow();
  const elapsed = session ? (now - Date.parse(session.started_at)) / 1000 : 0;
  const running = session?.status === "running";
  const people = live?.people ?? [];
  return (
    <section className="overflow-hidden rounded-2xl bg-room text-white shadow-float ring-1 ring-room-line motion-safe:animate-rise">
      <div className="flex min-h-14 flex-wrap items-center justify-between gap-x-3 gap-y-1 bg-gradient-to-r from-room-2 to-room px-4 py-2.5">
        {session ? (
          <>
            <div className="flex min-w-0 items-center gap-2.5">
              {isLive ? (
                <span className="inline-flex items-center gap-1.5 rounded bg-[#d93b3b] px-1.5 py-0.5 text-[11px] font-semibold tracking-wide">
                  <Ping color="#ffffff" className="scale-75" />
                  LIVE
                </span>
              ) : (
                <span className="rounded bg-white/10 px-1.5 py-0.5 text-[11px] font-semibold tracking-wide text-white/80">VIDEO</span>
              )}
              <h2 className="truncate font-semibold">{session.camera_name}</h2>
              <span
                className={cx(
                  "inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium",
                  running ? "bg-[#0aac23]/15 text-[#7ee08f]" : "bg-white/10 text-white/70",
                )}
              >
                <span aria-hidden className={cx("size-1.5 rounded-full", running ? "bg-[#3ddc5a]" : "bg-white/50")} />
                {running ? "Tracking" : "Starting"}
              </span>
            </div>
            <div className="flex shrink-0 items-center gap-3 text-sm text-white/70 tabular">
              {running && (
                <span className="inline-flex items-center gap-1" title="Running for">
                  <Timer className="size-4" aria-hidden />
                  {fmtDuration(elapsed)}
                </span>
              )}
              {live?.fps ? <span title="Pictures processed per second">{live.fps.toFixed(1)} fps</span> : null}
            </div>
          </>
        ) : (
          <div>
            <h2 className="text-[15px] font-semibold">Preview</h2>
            <p className="text-sm text-white/60">The picture the worker sees, with its boxes.</p>
          </div>
        )}
      </div>

      <div className="px-3 pb-3">
        <div className={cx("relative aspect-video overflow-hidden rounded-xl bg-black", running && frame && "motion-safe:animate-glow")}>
          {session && frame && (
            // Blob URLs of the worker's JPEG frames; next/image has nothing to optimise here.
            // eslint-disable-next-line @next/next/no-img-element
            <img src={frame} alt={`Live view of ${session.camera_name}`} className="absolute inset-0 size-full object-contain" />
          )}
          {session && !frame && (
            <div className="absolute inset-0 flex items-center justify-center gap-2 text-sm text-white/70">
              <span
                aria-hidden
                className="absolute inset-x-0 top-0 h-1/3 bg-gradient-to-b from-transparent via-white/[0.07] to-transparent motion-safe:animate-scan"
              />
              <span className="size-2 animate-pulse rounded-full bg-white/60 motion-reduce:animate-none" aria-hidden />
              {session.status === "starting" ? `Starting: opening the ${isLive ? "camera" : "video"}…` : "Waiting for the first frame…"}
            </div>
          )}
          {!session && (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 px-6 text-center text-white/80">
              <span className="mb-2 flex size-12 items-center justify-center rounded-full bg-white/10 ring-1 ring-white/15">
                <ScanEye className="size-5" aria-hidden />
              </span>
              <p className="font-medium">Nothing is being tracked</p>
              <p className="text-sm text-white/60">Pick a camera and press Start.</p>
            </div>
          )}
          <Corners />
        </div>
      </div>

      {session && <StateMeter people={people} />}
      {session && <Sending cameraId={session.camera_id} />}
      {session && (session.worker_id || running) && (
        <div className="border-t border-room-line px-4 py-3 text-sm text-white/60">
          Started {fmtTime(session.started_at, browserTz())}
          {session.worker_id && (
            <>
              {" "}
              on <span className="font-medium text-white">{session.worker_id}</span>
              {session.worker_device ? ` (${session.worker_device})` : ""}
            </>
          )}
          .
        </div>
      )}
      {!session && last?.ended_at && (
        <div className="border-t border-room-line px-4 py-3 text-sm text-white/60">
          Last run: <span className="font-medium text-white">{last.camera_name}</span> {END_TEXT[last.end_reason ?? ""] ?? "ended"}
          {last.error ? `: ${last.error.replace(/[.\s]+$/, "")}.` : "."}
          {last.worker_id && (
            <span>
              {" "}
              Ran on <span className="font-medium text-white">{last.worker_id}</span>
              {last.worker_device ? ` (${last.worker_device})` : ""}.
            </span>
          )}
        </div>
      )}
    </section>
  );
}

/** Camera-viewfinder corners over the picture. */
function Corners() {
  const c = "pointer-events-none absolute size-5 border-white/45";
  return (
    <>
      <span aria-hidden className={cx(c, "top-2.5 left-2.5 rounded-tl-md border-t-2 border-l-2")} />
      <span aria-hidden className={cx(c, "top-2.5 right-2.5 rounded-tr-md border-t-2 border-r-2")} />
      <span aria-hidden className={cx(c, "bottom-2.5 left-2.5 rounded-bl-md border-b-2 border-l-2")} />
      <span aria-hidden className={cx(c, "right-2.5 bottom-2.5 rounded-br-md border-r-2 border-b-2")} />
    </>
  );
}

/** How many people are in each state right now: a number and a bar per state. */
function StateMeter({ people }: { people: LivePerson[] }) {
  const inView = people.filter((p) => p.visible);
  const total = Math.max(1, inView.length);
  const cells = [
    ...LIVE_STATES.map((s) => ({ key: s, label: STATE_LABEL[s], color: STATE_COLOR[s], n: inView.filter((p) => p.state === s).length })),
    { key: "hidden", label: "Out of sight", color: "#8a94a6", n: people.length - inView.length },
  ];
  return (
    <div className="grid grid-cols-2 gap-px border-t border-room-line bg-room-line sm:grid-cols-4">
      {cells.map((c) => (
        <div key={c.key} className="bg-room px-4 py-3">
          <div className="flex items-center gap-1.5 text-xs text-white/60">
            <span aria-hidden className="size-2 rounded-full" style={{ background: c.color }} />
            {c.label}
          </div>
          <div className="mt-1 text-2xl leading-none font-semibold tabular">
            <CountUp value={c.n} format={(v) => String(Math.round(v))} duration={400} />
          </div>
          <div className="mt-2 h-1 rounded-full bg-white/10">
            <div
              className="h-full rounded-full transition-[width] duration-500 ease-out motion-reduce:transition-none"
              style={{ width: `${c.key === "hidden" ? 0 : (100 * c.n) / total}%`, background: c.color }}
            />
          </div>
        </div>
      ))}
    </div>
  );
}

/** This device is the camera: what it sends, and a button to use its other camera. */
function Sending({ cameraId }: { cameraId: string }) {
  const [feed, feeder] = useCameraFeed();
  if (feed.cameraId !== cameraId) return null;
  const other = feed.side === "back" ? "front" : "back";
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-t border-room-line bg-brand/15 px-4 py-2.5 text-sm">
      <span className="flex min-w-0 items-start gap-2" role="status">
        <Smartphone className="mt-0.5 size-4 shrink-0 text-[#a99bff]" aria-hidden />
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

function InView({ selected, onSelect }: { selected: number | null; onSelect: (t: number | null) => void }) {
  const { live, liveAt, status } = useLive();
  const now = useNow();
  const [filter, setFilter] = useState<Filter>(null);
  const people = [...(live?.people ?? [])].sort((a, b) => sortKey(a).localeCompare(sortKey(b), undefined, { numeric: true }));
  const count = (f: Exclude<Filter, null>) => people.filter((p) => matches(p, f)).length;
  const shown = filter ? people.filter((p) => matches(p, filter)) : people;
  const chips: { f: Filter; label: string; color?: string; n: number }[] = [
    { f: null, label: "All", n: people.length },
    ...LIVE_STATES.map((s) => ({ f: s as Filter, label: STATE_LABEL[s], color: STATE_COLOR[s], n: count(s) })),
    ...(count("hidden") > 0 ? [{ f: "hidden" as Filter, label: "Out of sight", color: "#8a94a6", n: count("hidden") }] : []),
  ];
  return (
    <Card className="self-start overflow-hidden motion-safe:animate-rise">
      <CardHeader
        title="In view"
        sub={status?.session ? `${people.length} ${people.length === 1 ? "person" : "people"}` : undefined}
        right={
          status?.session ? (
            <span className="flex size-9 items-center justify-center rounded-lg bg-brand-soft text-brand">
              <Users className="size-4" aria-hidden />
            </span>
          ) : undefined
        }
      />
      {!status?.session && <Empty icon={ScanEye} title="No camera running" />}
      {status?.session && people.length === 0 && <Empty title="Nobody in view yet" />}
      {people.length > 0 && (
        <>
          <div className="flex flex-wrap gap-1.5 px-5 pb-3" role="group" aria-label="Show">
            {chips.map((c) => (
              <button
                key={c.label}
                type="button"
                aria-pressed={filter === c.f}
                onClick={() => setFilter(c.f)}
                className={cx(
                  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors",
                  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
                  filter === c.f ? "border-ink bg-ink text-white" : "border-hairline bg-surface text-ink-2 hover:border-ink/25 hover:text-ink",
                )}
              >
                {c.color && <span aria-hidden className="size-1.5 rounded-full" style={{ background: c.color }} />}
                {c.label}
                <span className="tabular opacity-70">{c.n}</span>
              </button>
            ))}
          </div>
          <ul className="space-y-1.5 border-t border-hairline p-2">
            {shown.map((p, i) => (
              <PersonRow
                key={p.track}
                p={p}
                index={i}
                seconds={p.seconds == null ? null : p.seconds + Math.max(0, now - liveAt) / 1000}
                selected={selected === p.track}
                onClick={() => onSelect(selected === p.track ? null : p.track)}
              />
            ))}
            {shown.length === 0 && <li className="px-3 py-6 text-center text-sm text-ink-2">Nobody in this state right now.</li>}
          </ul>
        </>
      )}
    </Card>
  );
}

function PersonRow({
  p,
  index,
  seconds,
  selected,
  onClick,
}: {
  p: LivePerson;
  index: number;
  seconds: number | null;
  selected: boolean;
  onClick: () => void;
}) {
  // The state when the row appeared: a later change lights the row up in the new state's colour.
  const [firstState] = useState(p.state);
  const color = p.state ? STATE_COLOR[p.state] : "#c2c2c2";
  return (
    <li style={stagger(index)} className="motion-safe:animate-slide-in">
      <button
        type="button"
        aria-pressed={selected}
        onClick={onClick}
        title={selected ? "Show everyone's activity" : "Show only this person's activity"}
        className={cx(
          "relative flex w-full items-center gap-3 overflow-hidden rounded-xl border py-2.5 pr-3 pl-4 text-left transition",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
          selected ? "border-brand/40 bg-brand-soft/60 shadow-card" : "border-transparent hover:border-hairline hover:bg-wash/60",
          !p.visible && "opacity-60",
        )}
      >
        <span aria-hidden className="absolute inset-y-2 left-1.5 w-1 rounded-full transition-colors duration-500" style={{ background: color }} />
        {p.state !== firstState && (
          <span
            key={p.state ?? "none"}
            aria-hidden
            className="pointer-events-none absolute inset-0 opacity-0 motion-safe:animate-flash"
            style={{ background: p.state ? STATE_SOFT[p.state] : undefined }}
          />
        )}
        <Avatar personId={p.person_id} label={p.label ?? `${p.track}`} size={36} className="relative ring-2 ring-white" />
        <div className="relative min-w-0 flex-1">
          <div className="text-sm font-medium break-words">{p.label ?? (p.status === "pending" ? "Checking…" : "Not recognised yet")}</div>
          <div className="text-xs text-ink-2">
            Track {p.track}
            {!p.visible && " · out of sight"}
          </div>
        </div>
        <StateChip state={p.state} since={seconds == null ? undefined : fmtDuration(seconds)} className="relative" />
      </button>
    </li>
  );
}

function matches(p: LivePerson, f: Exclude<Filter, null>): boolean {
  return f === "hidden" ? !p.visible : p.visible && p.state === f;
}

function sortKey(p: LivePerson): string {
  return p.label ? `0 ${p.label}` : `1 ${p.track}`;
}

const KIND_ICON = { enter: LogIn, leave: LogOut, hidden: EyeOff, back: Eye, named: ScanFace, state: ArrowRightLeft } as const;

/** What changed, as it happens: came into view, changed state, recognised, out of sight, left. */
function Activity({ selected, onClear }: { selected: number | null; onClear: () => void }) {
  const feed = useFeed();
  const events = selected == null ? feed : feed.filter((e) => e.track === selected);
  const tz = browserTz();
  const whoSelected = feed.find((e) => e.track === selected)?.who;
  return (
    <Card className="overflow-hidden motion-safe:animate-rise">
      <CardHeader
        title="Activity"
        sub={selected != null ? `Only ${whoSelected ?? `track ${selected}`}` : "Changes as they happen, newest first."}
        right={
          selected != null ? (
            <Button size="sm" variant="ghost" onClick={onClear}>
              <X className="size-3.5" aria-hidden /> Show everyone
            </Button>
          ) : undefined
        }
      />
      {events.length === 0 ? (
        <p className="border-t border-hairline px-5 py-6 text-sm text-ink-2">
          Nothing yet. When someone comes into view or changes state, it shows here.
        </p>
      ) : (
        <ol className="max-h-[300px] divide-y divide-hairline overflow-y-auto border-t border-hairline">
          {events.map((e) => (
            <FeedRow key={e.id} e={e} tz={tz} />
          ))}
        </ol>
      )}
    </Card>
  );
}

function FeedRow({ e, tz }: { e: FeedEvent; tz: string }) {
  const Icon = KIND_ICON[e.kind];
  const tint = e.kind === "state" && e.state ? STATE_SOFT[e.state] : "#f1f3f6";
  const ink = e.kind === "state" && e.state ? STATE_COLOR[e.state] : "#5d6676";
  return (
    <li className="flex items-center gap-3 px-5 py-2.5 text-sm motion-safe:animate-slide-in">
      <span className="flex size-7 shrink-0 items-center justify-center rounded-full" style={{ background: tint, color: ink }}>
        <Icon className="size-3.5" aria-hidden />
      </span>
      <span className="min-w-0 flex-1">
        <span className="font-medium">{e.who}</span> {feedText(e)}
      </span>
      <time className="shrink-0 text-xs text-ink-2 tabular" dateTime={new Date(e.at).toISOString()}>
        {fmtTime(e.at, tz, true)}
      </time>
    </li>
  );
}

function feedText(e: FeedEvent) {
  switch (e.kind) {
    case "enter":
      return e.state ? (
        <>
          came into view, <StateChip state={e.state} className="ml-0.5 !py-0.5" />
        </>
      ) : (
        "came into view"
      );
    case "state":
      return (
        <>
          is now <StateChip state={e.state} className="ml-0.5 !py-0.5" />
        </>
      );
    case "named":
      return `was recognised (track ${e.track})`;
    case "hidden":
      return "is out of sight";
    case "back":
      return "is back in view";
    case "leave":
      return "left the view";
  }
}
