import { Cctv, Film, type LucideIcon, Webcam } from "lucide-react";

import type { SourceType } from "./types";

// The three kinds of camera source, as the Cameras and Live pages show them.
export const KINDS: { kind: SourceType; label: string; tag: string; icon: LucideIcon }[] = [
  { kind: "file", label: "Video file", tag: "File", icon: Film },
  { kind: "device", label: "Live camera", tag: "Camera", icon: Webcam },
  { kind: "rtsp", label: "RTSP", tag: "RTSP", icon: Cctv },
];

export const kindOf = (t: string) => KINDS.find((k) => k.kind === t) ?? KINDS[0];
