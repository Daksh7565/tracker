"""Run the pose model + ByteTrack over clips; write annotated videos and a tracking summary.

Run from the repo root:
    worker\\.venv\\Scripts\\python scripts\\run_tracking.py                       # default clips
    worker\\.venv\\Scripts\\python scripts\\run_tracking.py --clips "sample video\\x.mp4" --size m

Outputs in outputs/track/: one annotated .mp4 per clip, a snapshot sheet per clip, summary.md.
"""

from __future__ import annotations

import argparse
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
import yaml

from vision.draw import draw_tracks
from vision.models import YoloPose
from vision.tracking import ByteTracker, TrackerConfig
from vision.video import FileSource

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CLIPS = [
    "samples/pexels-9883925-hd_1920_1080_30fps.mp4",
    "samples/pexels-8449543-hd_1920_1080_25fps.mp4",
    "samples/pexels-14084529-hd_1920_1080_25fps.mp4",
    "samples/pexels-7581202-hd_1920_1080_30fps.mp4",
    "sample video/istockphoto-2226585003-640_adpp_is.mp4",
    "sample video/istockphoto-1289002194-640_adpp_is.mp4",
]
OUT_WIDTH = 960


@dataclass
class IdStats:
    first: float
    last: float
    frames: int = 0
    refound: int = 0
    lost_spells: list[float] = field(default_factory=list)


def clip_id(path: Path) -> str:
    parts = path.stem.split("-")
    return parts[1] if len(parts) > 1 else path.stem


def run_clip(path: Path, pose: YoloPose, tracker_cfg: TrackerConfig, fps: float, out: Path) -> str:
    src = FileSource(path, fps)
    tracker = ByteTracker(tracker_cfg)
    scale = OUT_WIDTH / src.width
    size = (OUT_WIDTH, int(round(src.height * scale / 2) * 2))
    writer = cv2.VideoWriter(str(out / f"{clip_id(path)}.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), src.fps, size)
    snap_times = list(np.linspace(0, src.duration * 0.95, 6))
    snaps: list[np.ndarray] = []
    stats: dict[int, IdStats] = {}
    lost_since: dict[int, float] = {}
    frames, max_people, infer_ms, removed = 0, 0, [], 0

    for t, frame in src:
        t0 = time.perf_counter()
        dets = pose(frame)
        infer_ms.append(1000 * (time.perf_counter() - t0))
        result = tracker.update(dets, t)
        frames += 1
        max_people = max(max_people, len(result.tracks))
        removed += len(result.removed)
        for tr in result.tracks:
            s = stats.setdefault(tr.track_id, IdStats(first=t, last=t))
            s.last, s.frames = t, s.frames + 1
            if tr in result.refound:
                s.refound += 1
                s.lost_spells.append(t - lost_since.pop(tr.track_id, t))
        for tr in result.lost:
            lost_since.setdefault(tr.track_id, tr.last_seen)

        draw_tracks(frame, result.tracks, result.lost)
        small = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
        cv2.putText(small, f"t={t:5.1f}s  people={len(result.tracks)}", (10, size[1] - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)  # fmt: skip
        writer.write(small)
        if snap_times and t >= snap_times[0]:
            snap_times.pop(0)
            snaps.append(cv2.resize(small, (480, int(480 * size[1] / size[0]))))
    writer.release()
    src.close()

    if snaps:
        while len(snaps) % 3:
            snaps.append(np.zeros_like(snaps[0]))
        sheet = np.vstack([np.hstack(snaps[i : i + 3]) for i in range(0, len(snaps), 3)])
        cv2.imwrite(str(out / f"{clip_id(path)}-sheet.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 80])

    late = sum(1 for s in stats.values() if s.first > 1.0)
    refound = sum(s.refound for s in stats.values())
    gaps = [g for s in stats.values() for g in s.lost_spells]
    lines = [
        f"### {clip_id(path)} ({src.duration:.0f} s at {src.fps:.0f} fps, {frames} frames)",
        "",
        f"- IDs: {len(stats)} confirmed; {late} of them first seen after the first second; most at once: {max_people}",
        f"- Lost then found again: {refound} times"
        + (f" (gaps {min(gaps):.1f}-{max(gaps):.1f} s)" if gaps else "")
        + f"; removed after the grace period: {removed}",
        f"- Pose model: {np.median(infer_ms):.0f} ms per frame (median, {pose.backend})",
        "",
        "| ID | First seen | Last seen | Frames tracked | Found again |",
        "|---|---|---|---|---|",
        *[
            f"| {i} | {s.first:.1f} s | {s.last:.1f} s | {s.frames} | {s.refound} |"
            for i, s in sorted(stats.items())
        ],
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--clips", nargs="+", default=DEFAULT_CLIPS)
    parser.add_argument("--size", default="s", choices=["n", "s", "m", "l", "x"])
    parser.add_argument("--backend", default="auto")
    parser.add_argument("--fps", type=float, default=None, help="processing rate (default: config)")
    parser.add_argument("--config", default=str(ROOT / "worker" / "config.yaml"))
    parser.add_argument("--out", default=str(ROOT / "outputs" / "track"))
    args = parser.parse_args()

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    fps = args.fps or cfg["pipeline"]["process_fps"]
    tracker_cfg = TrackerConfig.from_dict(cfg["tracker"])
    pose = YoloPose(
        ROOT / "worker" / "weights" / f"yolo11{args.size}-pose.onnx", args.backend,
        min_confidence=cfg["models"]["pose"]["min_confidence"], nms_iou=cfg["models"]["pose"]["nms_iou"],
    )  # fmt: skip
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    sections = [f"# Tracking run: yolo11{args.size}-pose on {pose.backend}, {fps:g} fps", "", f"Tracker: {tracker_cfg}", ""]
    for clip in args.clips:
        path = ROOT / clip if not Path(clip).is_absolute() else Path(clip)
        if not path.exists():
            print(f"skip {clip}: not found")
            continue
        section = run_clip(path, pose, tracker_cfg, fps, out)
        print(section, flush=True)
        sections.append(section)
    (out / "summary.md").write_text("\n".join(sections), encoding="utf-8")
    print(f"saved videos, sheets and summary.md in {out}")


if __name__ == "__main__":
    main()
