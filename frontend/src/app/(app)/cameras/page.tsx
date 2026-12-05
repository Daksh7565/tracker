"use client";

import { AlertTriangle, Pencil, Plus, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import useSWR from "swr";

import { Button, Card, CardHeader, Empty, ErrorNote, PageTitle, Spinner, cx } from "@/components/ui";
import { api } from "@/lib/api";
import { useLive } from "@/lib/live";
import type { Camera } from "@/lib/types";

const OTHER = "__other__";

export default function CamerasPage() {
  const { data: cameras, error, mutate } = useSWR<Camera[]>("/api/cameras");
  const { status } = useLive();
  const videos = status?.worker.connected ? status.worker.videos : null; // null: unknown (no worker)
  const [editing, setEditing] = useState<Camera | "new" | null>(null);
  const [rowError, setRowError] = useState<unknown>(null);

  async function remove(c: Camera) {
    if (!window.confirm(`Remove "${c.name}"? Its recorded time stays.`)) return;
    setRowError(null);
    try {
      await api(`/api/cameras/${c.id}`, { method: "DELETE" });
      await mutate();
    } catch (e) {
      setRowError(e);
    }
  }

  return (
    <>
      <PageTitle
        title="Cameras"
        sub="Each camera is a video file the worker plays (phase 1), or later a live RTSP camera."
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
          onDone={async (changed) => {
            setEditing(null);
            if (changed) await mutate();
          }}
        />
      )}
      <Card>
        <ErrorNote error={error ?? rowError} className="m-5" />
        {!cameras && !error && (
          <div className="px-5">
            <Spinner />
          </div>
        )}
        {cameras && cameras.length === 0 && <Empty title="No cameras yet">Add one to start tracking.</Empty>}
        {cameras && cameras.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <thead>
                <tr className="border-b border-hairline text-left text-xs text-ink-2">
                  <th className="py-2 pl-5 font-medium">Name</th>
                  <th className="py-2 font-medium">Source</th>
                  <th className="py-2 font-medium">Status</th>
                  <th className="py-2 pr-5" />
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline">
                {cameras.map((c) => {
                  const missing = c.source_type === "file" && videos && videos.length > 0 && !videos.includes(c.source_uri);
                  return (
                    <tr key={c.id}>
                      <td className="py-3 pl-5 font-medium">{c.name}</td>
                      <td className="py-3">
                        <div className="flex items-center gap-1.5">
                          <span className="rounded bg-wash px-1.5 py-0.5 text-xs text-ink-2">{c.source_type === "file" ? "File" : "RTSP"}</span>
                          <span className="break-all">{c.source_uri}</span>
                        </div>
                        {missing && (
                          <div className="mt-1 flex items-center gap-1 text-xs text-ink-2">
                            <AlertTriangle className="size-3.5 text-warning" aria-hidden />
                            Not in the worker&apos;s video folder
                          </div>
                        )}
                      </td>
                      <td className="py-3">{c.running ? <span className="font-medium">Tracking now</span> : <span className="text-ink-2">Idle</span>}</td>
                      <td className="py-3 pr-5">
                        <div className="flex justify-end gap-1">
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

function CameraForm({
  camera,
  taken,
  videos,
  onDone,
}: {
  camera: Camera | null;
  taken: string[]; // the other cameras' names, lower case
  videos: string[] | null;
  onDone: (changed: boolean) => void;
}) {
  const [name, setName] = useState(camera?.name ?? "");
  const clash = taken.includes(name.trim().toLowerCase());
  const [kind, setKind] = useState<"file" | "rtsp">(camera?.source_type ?? "file");
  const known = videos ?? [];
  const startUri = camera?.source_uri ?? "";
  const [choice, setChoice] = useState(
    camera?.source_type === "file" && known.includes(startUri) ? startUri : known.length && !camera ? known[0] : OTHER,
  );
  const [typed, setTyped] = useState(camera && !known.includes(startUri) ? startUri : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const uri = kind === "file" && choice !== OTHER ? choice : typed.trim();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = { name: name.trim(), source_type: kind, source_uri: uri };
      if (camera) await api(`/api/cameras/${camera.id}`, { method: "PATCH", body });
      else await api("/api/cameras", { method: "POST", body });
      onDone(true);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  const input = "mt-1 h-9 w-full rounded-md border border-hairline bg-surface px-3 text-sm outline-none focus:border-ink";
  return (
    <Card className="mb-5">
      <CardHeader title={camera ? `Edit ${camera.name}` : "Add a camera"} />
      <form onSubmit={submit} className="grid gap-4 px-5 pb-5 md:grid-cols-[1fr_auto_2fr]">
        <div>
          <label htmlFor="cam-name" className="text-sm font-medium">
            Name
          </label>
          <input
            id="cam-name"
            required
            maxLength={100}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Desk A"
            aria-describedby={clash ? "cam-name-clash" : undefined}
            className={input}
          />
          {clash && (
            <p id="cam-name-clash" className="mt-1 flex items-center gap-1 text-xs text-ink-2">
              <AlertTriangle className="size-3.5 text-warning" aria-hidden />
              Another camera has this name.
            </p>
          )}
        </div>
        <fieldset>
          <legend className="text-sm font-medium">Source</legend>
          <div className="mt-1 flex h-9 overflow-hidden rounded-md border border-hairline text-sm">
            {(["file", "rtsp"] as const).map((k) => (
              <label key={k} className={cx("flex cursor-pointer items-center px-3", kind === k ? "bg-ink text-white" : "bg-surface hover:bg-wash")}>
                <input type="radio" name="kind" value={k} checked={kind === k} onChange={() => setKind(k)} className="sr-only" />
                {k === "file" ? "Video file" : "RTSP camera"}
              </label>
            ))}
          </div>
        </fieldset>
        <div>
          {kind === "file" ? (
            <>
              <label htmlFor="cam-video" className="text-sm font-medium">
                Video
              </label>
              {known.length > 0 && (
                <select id="cam-video" value={choice} onChange={(e) => setChoice(e.target.value)} className={input}>
                  {known.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                  <option value={OTHER}>Another path (type it)…</option>
                </select>
              )}
              {(known.length === 0 || choice === OTHER) && (
                <input
                  id={known.length ? "cam-path" : "cam-video"}
                  required
                  value={typed}
                  onChange={(e) => setTyped(e.target.value)}
                  placeholder="file name in the worker's video folder, or a full path"
                  className={input}
                />
              )}
              <p className="mt-1 text-xs text-ink-2">
                {videos === null
                  ? "Connect the worker to pick from its video folder."
                  : known.length === 0
                    ? "The worker's video folder has no videos yet."
                    : `${known.length} video${known.length === 1 ? "" : "s"} in the worker's folder.`}
              </p>
            </>
          ) : (
            <>
              <label htmlFor="cam-rtsp" className="text-sm font-medium">
                Camera address
              </label>
              <input id="cam-rtsp" required value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="rtsp://camera-address/stream" className={input} />
              <p className="mt-1 text-xs text-ink-2">Live cameras come in phase 2 and are not tested yet.</p>
            </>
          )}
        </div>
        <div className="flex items-center gap-2 md:col-span-3">
          <Button type="submit" variant="primary" busy={busy} disabled={!name.trim() || !uri || clash}>
            {camera ? "Save" : "Add camera"}
          </Button>
          <Button type="button" variant="ghost" onClick={() => onDone(false)}>
            Cancel
          </Button>
          <ErrorNote error={error} className="ml-2" />
        </div>
      </form>
    </Card>
  );
}
