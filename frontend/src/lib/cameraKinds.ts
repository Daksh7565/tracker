import { Cctv, Film, type LucideIcon, Smartphone, Webcam } from "lucide-react";

import type { Camera, SourceType } from "./types";

// The kinds of camera source, as the Cameras and Live pages show them.
export const KINDS: { kind: SourceType; label: string; tag: string; icon: LucideIcon }[] = [
  { kind: "file", label: "Video file", tag: "File", icon: Film },
  { kind: "device", label: "Live camera", tag: "Camera", icon: Webcam },
  { kind: "browser", label: "Phone camera", tag: "Phone", icon: Smartphone },
  { kind: "rtsp", label: "RTSP", tag: "RTSP", icon: Cctv },
];

export const kindOf = (t: string) => KINDS.find((k) => k.kind === t) ?? KINDS[0];

/** A phone camera's side: "back" or "front". */
export const sideLabel = (side: string) => (side === "front" ? "Front camera" : "Back camera");

/** The one-line source shown under a camera's name. */
export function sourceText(c: Camera): string {
  if (c.source_type === "device") return `Live camera · ${c.source_uri}`;
  if (c.source_type === "browser") return `Phone camera · ${sideLabel(c.source_uri).toLowerCase()}`;
  return c.source_uri;
}
