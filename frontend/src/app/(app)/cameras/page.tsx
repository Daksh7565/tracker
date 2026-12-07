"use client";

import { AlertTriangle, Pencil, Plus, Trash2, Video } from "lucide-react";
import { type FormEvent, useState } from "react";
import useSWR from "swr";

import { Button, Card, CardHeader, Empty, ErrorNote, Loading, PageTitle, Pill, Skeleton, cx } from "@/components/ui";
import { api } from "@/lib/api";
import { KINDS, kindOf, sideLabel } from "@/lib/cameraKinds";
import { useLive } from "@/lib/live";
import { useToast } from "@/lib/toast";
import { browserTz, dayIn, fmtDay, fmtTime } from "@/lib/format";
import type { Camera, KnownCameras, SourceType } from "@/lib/types";

const OTHER = "__other__";
const INPUT =
  "mt-1.5 h-10 w-full rounded-lg border border-hairline bg-surface px-3 text-sm shadow-card outline-none focus:border-brand focus:ring-4 focus:ring-brand/15";

export default function CamerasPage() {
  const { data: cameras, error, mutate } = useSWR<Camera[]>("/api/cameras");
  const { status } = useLive();
  const on = !!status?.worker.connected;
  const videos = on ? status.worker.videos : null; // null: unknown (no worker)
  const devices = on ? (status.worker.devices ?? []) : null; // the connected worker's cameras
  const remembered = on ? null : (status?.last_devices ?? null); // no worker: the cameras one last reported
  const [editing, setEditing] = useState<Camera | "new" | null>(null);
  const [rowError, setRowError] = useState<unknown>(null);
  const toast = useToast();

  async function remove(c: Camera) {
    if (!window.confirm(`Remove "${c.name}"? Its recorded time stays.`)) return;
    setRowError(null);
    try {
      await api(`/api/cameras/${c.id}`, { method: "DELETE" });
      await mutate();
      toast({ tone: "success", title: `Removed ${c.name}`, body: "Its recorded time stays." });
    } catch (e) {
      setRowError(e);
    }
  }

  return (
    <>
      <PageTitle
        title="Cameras"
        sub="A video file the worker plays, a live camera plugged into the worker's computer (webcam, Iriun, OBS), a phone's own camera sent from this dashboard, or an RTSP address."
        right={
          editing === null && (
            <Button variant="primary" onClick={() => setEditing("new")}>
              <Plus className="size-4" aria-hidden /> Add camera
            </Button>
          )
        }
      />
      {editing !== null && (
        <CameraForm
          key={editing === "new" ? "new" : editing.id}
          camera={editing === "new" ? null : editing}
          taken={(cameras ?? []).filter((c) => editing === "new" || c.id !== editing.id).map((c) => c.name.toLowerCase())}
          videos={videos}
          devices={devices}
          remembered={remembered}
          onDone={async (saved) => {
            setEditing(null);
            if (saved) {
              await mutate();
              toast({ tone: "success", title: editing === "new" ? `Added ${saved}` : `Saved ${saved}` });
            }
          }}
        />
      )}
      <Card className="overflow-hidden">
        <ErrorNote error={error ?? rowError} className="m-5" />
        {!cameras && !error && (
          <Loading className="space-y-4 p-5">
            {[0, 1, 2].map((i) => (
              <div key={i} className="flex items-center gap-4">
                <Skeleton className="size-9 rounded-lg" />
                <Skeleton className="h-4 w-32" />
                <Skeleton className="h-4 flex-1" />
                <Skeleton className="h-6 w-20 rounded-full" />
              </div>
            ))}
          </Loading>
        )}
        {cameras && cameras.length === 0 && (
          <Empty icon={Video} title="No cameras yet">
            Add one to start tracking.
          </Empty>
        )}
        {cameras && cameras.length > 0 && (
          // On a phone each row stacks (name and status, then the source, then the buttons) instead of scrolling sideways.
          <div className="sm:overflow-x-auto">
            <table className="w-full text-sm max-sm:block sm:min-w-[640px]">
              <thead className="max-sm:sr-only">
                <tr className="border-b border-hairline bg-page text-left text-xs text-ink-2">
                  <th className="py-2.5 pl-5 font-medium">Name</th>
                  <th className="py-2.5 font-medium">Source</th>
                  <th className="py-2.5 font-medium">Status</th>
                  <th className="py-2.5 pr-5" />
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline max-sm:block">
                {cameras.map((c) => {
                  const warning =
                    c.source_type === "file" && videos && videos.length > 0 && !videos.includes(c.source_uri)
                      ? "Not in the worker's video folder"
                      : c.source_type === "device" && devices && !devices.includes(c.source_uri)
                        ? "Not connected to the worker's computer now"
                        : null;
                  const kind = kindOf(c.source_type);
                  const Icon = kind.icon;
                  return (
                    <tr
                      key={c.id}
                      className="transition-colors hover:bg-page max-sm:grid max-sm:grid-cols-[minmax(0,1fr)_auto] max-sm:items-center max-sm:gap-x-3 max-sm:gap-y-1.5 max-sm:px-4 max-sm:py-3"
                    >
                      <td className="py-3 pl-5 font-medium max-sm:col-start-1 max-sm:row-start-1 max-sm:p-0">
                        <span className="flex items-center gap-3">
                          <span
                            aria-hidden
                            className={cx(
                              "flex size-9 shrink-0 items-center justify-center rounded-lg",
                              c.running ? "bg-brand text-white" : "bg-wash text-ink-2",
                            )}
                          >
                            <Icon className="size-4" />
                          </span>
                          {c.name}
                        </span>
                      </td>
                      <td className="py-3 max-sm:col-span-2 max-sm:row-start-2 max-sm:p-0 max-sm:pl-12">
                        <div className="flex items-center gap-2">
                          <Pill>{kind.tag}</Pill>
                          <span className="break-all">{c.source_type === "browser" ? sideLabel(c.source_uri) : c.source_uri}</span>
                        </div>
                        {warning && (
                          <div className="mt-1 flex items-center gap-1 text-xs text-ink-2">
                            <AlertTriangle className="size-3.5 text-warning" aria-hidden />
                            {warning}
                          </div>
                        )}
                      </td>
                      <td className="py-3 max-sm:col-start-2 max-sm:row-start-1 max-sm:p-0">
                        {c.running ? (
                          <Pill tone="good" dot="#0aac23">
                            Tracking now
                          </Pill>
                        ) : (
                          <Pill>Idle</Pill>
                        )}
                      </td>
                      <td className="py-3 pr-5 max-sm:col-span-2 max-sm:row-start-3 max-sm:p-0 max-sm:pl-10">
                        <div className="flex justify-end gap-1 max-sm:justify-start">
                          <Button size="sm" variant="ghost" onClick={() => setEditing(c)} aria-label={`Edit ${c.name}`}>
                            <Pencil className="size-4" aria-hidden /> Edit
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={c.running}
                            title={c.running ? "Stop it first" : undefined}
                            onClick={() => remove(c)}
                            aria-label={`Remove ${c.name}`}
                          >
                            <Trash2 className="size-4" aria-hidden /> Remove
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

/** A choice from what the worker reported, or a typed value. */
type Pick = { choice: string; typed: string };

function firstPick(options: string[], current: string | undefined): Pick {
  if (current && options.includes(current)) return { choice: current, typed: "" };
  if (!current && options.length) return { choice: options[0], typed: "" };
  return { choice: OTHER, typed: current ?? "" };
}

const pickValue = (p: Pick) => (p.choice !== OTHER ? p.choice : p.typed.trim());

/**
 * A pick that follows the worker's list while the form is open. When a list arrives (the worker connects)
 * and nothing is chosen or typed yet, its first item is chosen. A chosen item that leaves the list is kept
 * as typed text, so what was picked stays visible and is what gets saved.
 */
function usePick(options: string[] | null, current: string | undefined) {
  const [pick, setPick] = useState(() => firstPick(options ?? [], current));
  const key = (options ?? []).join("\n");
  const [seen, setSeen] = useState(key);
  if (key !== seen) {
    // Adjusting state to new props during render, as React recommends over an effect.
    setSeen(key);
    const list = options ?? [];
    if (pick.choice === OTHER && !pick.typed && list.length) setPick({ choice: list[0], typed: "" });
    else if (pick.choice !== OTHER && !list.includes(pick.choice)) setPick({ choice: OTHER, typed: pick.choice });
  }
  return [pick, setPick] as const;
}

/** "Sat, Dec 5 at 15:02", in the browser's timezone. */
function whenSeen(iso: string): string {
  const tz = browserTz();
  return `${fmtDay(dayIn(tz, Date.parse(iso)), { year: undefined })} at ${fmtTime(iso, tz)}`;
}

function CameraForm({
  camera,
  taken,
  videos,
  devices,
  remembered,
  onDone,
}: {
  camera: Camera | null;
  taken: string[]; // the other cameras' names, lower case
  videos: string[] | null;
  devices: string[] | null; // null: no worker connected
  remembered: KnownCameras | null; // with no worker: the cameras one last reported
  onDone: (saved: string | null) => void; // the name saved, or null if cancelled
}) {
  const [kind, setKind] = useState<SourceType>(camera?.source_type ?? "file");
  const current = (k: SourceType) => (camera?.source_type === k ? camera.source_uri : undefined);
  const cameraList = devices ?? remembered?.devices ?? null;
  const [file, setFile] = usePick(videos, current("file"));
  const [device, setDevice] = usePick(cameraList, current("device"));
  const [rtsp, setRtsp] = useState(current("rtsp") ?? "");
  const [side, setSide] = useState(current("browser") === "front" ? "front" : "back");
  // A new live camera takes the camera's own name until a name is typed. An existing camera keeps its name.
  const [typedName, setTypedName] = useState<string | null>(camera?.name ?? null);
  const autoName = typedName === null && kind === "device" ? pickValue(device) : "";
  const name = typedName ?? autoName;
  const clash = taken.includes(name.trim().toLowerCase());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const uri = kind === "file" ? pickValue(file) : kind === "device" ? pickValue(device) : kind === "browser" ? side : rtsp.trim();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = { name: name.trim(), source_type: kind, source_uri: uri };
      if (camera) await api(`/api/cameras/${camera.id}`, { method: "PATCH", body });
      else await api("/api/cameras", { method: "POST", body });
      onDone(body.name);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  const count = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
  return (
    <Card className="mb-6 border-brand/25 ring-4 ring-brand/5">
      <CardHeader title={camera ? `Edit ${camera.name}` : "Add a camera"} sub="Give it a name, then pick where its pictures come from." />
      <form onSubmit={submit} className="grid gap-5 px-5 pb-5 xl:grid-cols-[1fr_auto_2fr]">
        <div>
          <label htmlFor="cam-name" className="text-sm font-medium">
            Name
          </label>
          <input
            id="cam-name"
            required
            maxLength={100}
            value={name}
            onChange={(e) => setTypedName(e.target.value)}
            placeholder="e.g. Desk A"
            aria-describedby={clash ? "cam-name-clash" : autoName ? "cam-name-auto" : undefined}
            className={INPUT}
          />
          {clash ? (
            <p id="cam-name-clash" className="mt-1 flex items-center gap-1 text-xs text-ink-2">
              <AlertTriangle className="size-3.5 text-warning" aria-hidden />
              Another camera has this name.
            </p>
          ) : (
            autoName && (
              <p id="cam-name-auto" className="mt-1 text-xs text-ink-2">
                The camera&apos;s own name. Change it if you like.
              </p>
            )
          )}
        </div>
        <fieldset>
          <legend className="text-sm font-medium">Source</legend>
          {/* Two by two on a phone; one row from sm up. */}
          <div className="mt-1.5 grid grid-cols-2 gap-0.5 rounded-lg border border-hairline bg-page p-0.5 text-sm sm:flex">
            {KINDS.map(({ kind: k, label, icon: Icon }) => (
              <label
                key={k}
                className={cx(
                  "flex h-9 cursor-pointer items-center gap-1.5 rounded-md px-3 whitespace-nowrap has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-brand",
                  kind === k ? "bg-surface font-medium text-brand shadow-card" : "text-ink-2 hover:text-ink",
                )}
              >
                <input type="radio" name="kind" value={k} checked={kind === k} onChange={() => setKind(k)} className="sr-only" />
                <Icon className="size-4" aria-hidden />
                {label}
              </label>
            ))}
          </div>
        </fieldset>
        <div>
          {kind === "file" && (
            <Picker
              id="cam-video"
              label="Video"
              options={videos ?? []}
              pick={file}
              onPick={setFile}
              otherLabel="Another path (type it)…"
              placeholder="file name in the worker's video folder, or a full path"
              help={
                videos === null
                  ? "Connect the worker to pick from its video folder."
                  : videos.length === 0
                    ? "The worker's video folder has no videos yet."
                    : `${count(videos.length, "video")} in the worker's folder.`
              }
            />
          )}
          {kind === "device" && (
            <Picker
              id="cam-device"
              label="Camera"
              options={cameraList ?? []}
              pick={device}
              onPick={setDevice}
              otherLabel="Another name (type it)…"
              placeholder="the camera's name, e.g. OBS Virtual Camera"
              help={
                devices === null
                  ? remembered
                    ? `No worker is connected. These are the cameras ${remembered.worker_id} last reported, on ${whenSeen(remembered.at)}; start it before starting the camera.`
                    : "Start the worker on the computer the camera is plugged into, and its cameras appear here."
                  : devices.length === 0
                    ? "The worker's computer has no camera. Colab never has one; on the laptop, plug one in."
                    : `${count(devices.length, "camera")} on the worker's computer. For OBS, click Start Virtual Camera in OBS first.`
              }
            />
          )}
          {kind === "browser" && (
            <fieldset>
              <legend className="text-sm font-medium">Starts with</legend>
              <div className="mt-1.5 flex flex-wrap gap-x-5 gap-y-2 text-sm">
                {(["back", "front"] as const).map((s) => (
                  <label key={s} className="flex h-10 cursor-pointer items-center gap-2">
                    <input type="radio" name="side" value={s} checked={side === s} onChange={() => setSide(s)} className="size-4 accent-[#5b45e0]" />
                    {sideLabel(s)}
                  </label>
                ))}
              </div>
              <p className="mt-1 text-xs text-ink-2">
                The pictures come from the phone (or computer) that presses Start, through this dashboard in its browser, to the
                worker on the laptop or Colab. Keep that page open, with the screen on, while it tracks. You can switch to the other
                camera while it runs.
              </p>
            </fieldset>
          )}
          {kind === "rtsp" && (
            <>
              <label htmlFor="cam-rtsp" className="text-sm font-medium">
                Camera address
              </label>
              <input id="cam-rtsp" required value={rtsp} onChange={(e) => setRtsp(e.target.value)} placeholder="rtsp://camera-address/stream" className={INPUT} />
              <p className="mt-1 text-xs text-ink-2">Network cameras are not tested yet.</p>
            </>
          )}
        </div>
        <div className="flex items-center gap-2 md:col-span-3">
          <Button type="submit" variant="primary" busy={busy} disabled={!name.trim() || !uri || clash}>
            {camera ? "Save" : "Add camera"}
          </Button>
          <Button type="button" variant="ghost" onClick={() => onDone(null)}>
            Cancel
          </Button>
          <ErrorNote error={error} className="ml-2" />
        </div>
      </form>
    </Card>
  );
}

function Picker({
  id,
  label,
  options,
  pick,
  onPick,
  otherLabel,
  placeholder,
  help,
}: {
  id: string;
  label: string;
  options: string[];
  pick: Pick;
  onPick: (p: Pick) => void;
  otherLabel: string;
  placeholder: string;
  help: string;
}) {
  const typing = options.length === 0 || pick.choice === OTHER;
  return (
    <>
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      {options.length > 0 && (
        <select id={id} value={pick.choice} onChange={(e) => onPick({ ...pick, choice: e.target.value })} className={INPUT}>
          {options.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
          <option value={OTHER}>{otherLabel}</option>
        </select>
      )}
      {typing && (
        <input
          id={options.length ? `${id}-typed` : id}
          aria-label={options.length ? `${label}, typed` : undefined}
          required
          value={pick.typed}
          onChange={(e) => onPick({ ...pick, typed: e.target.value })}
          placeholder={placeholder}
          className={INPUT}
        />
      )}
      <p className="mt-1 text-xs text-ink-2">{help}</p>
    </>
  );
}
