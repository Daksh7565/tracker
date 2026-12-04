"""Run the full worker pipeline on video files, with no backend: models, tracker, activity, time segments.

Run from the repo root:
    worker\\.venv\\Scripts\\python scripts\\run_offline.py                          # default clips
    worker\\.venv\\Scripts\\python scripts\\run_offline.py --clips "sample video\\x.mp4" --size m

Outputs in outputs/activity/, per clip:
    <clip>.mp4             annotated video (box colour = state; "(phone?)" = this frame's raw label)
    <clip>-timeline.png    one bar per person across the clip
    <clip>-segments.csv    track, state, start, end, seconds
    <clip>-frames.csv      every frame's features per track (for tuning thresholds)
and summary.md with time per state per person.
"""

from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

import cv2
import numpy as np
import yaml

from vision.activity import ACTIVE_STATES, STATES
from vision.draw import draw_object_boxes, draw_people, timeline_image
from vision.models import YoloDetect, YoloPose
from vision.pipeline import Pipeline
from vision.video import FileSource

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CLIPS = [
    "samples/pexels-8449543-hd_1920_1080_25fps.mp4",
    "samples/pexels-9883925-hd_1920_1080_30fps.mp4",
    "samples/pexels-7581202-hd_1920_1080_30fps.mp4",
    "samples/pexels-3253209-hd_1920_1080_25fps.mp4",
    "samples/pexels-14084529-hd_1920_1080_25fps.mp4",
    "sample video/istockphoto-2226585003-640_adpp_is.mp4",
]
OUT_WIDTH = 960
FRAME_FIELDS = [
    "t", "track", "status", "visible", "score", "label", "state", "scale", "phone_in_hand",
    "phone_near_face", "work_class", "work_distance", "facing_away", "face_visible", "speed", "motion",
]  # fmt: skip


def clip_id(path: Path) -> str:
    parts = path.stem.split("-")
    return parts[1] if len(parts) > 1 else path.stem


def fmt_s(x: float) -> str:
    return f"{x:.1f}"


def run_clip(path: Path, cfg: dict, pose: YoloPose, detect: YoloDetect, fps: float, out: Path) -> str:
    src = FileSource(path, fps)
    pipe = Pipeline(cfg, pose, detect)
    name = clip_id(path)
    scale = OUT_WIDTH / src.width
    size = (OUT_WIDTH, int(round(src.height * scale / 2) * 2))
    writer = cv2.VideoWriter(str(out / f"{name}.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), src.fps, size)
    frames_csv = open(out / f"{name}-frames.csv", "w", newline="", encoding="utf-8")
    fw = csv.DictWriter(frames_csv, FRAME_FIELDS)
    fw.writeheader()
    ms, screen_drops, ghosts, t_end = [], 0, set(), 0.0

    for t, frame in src:
        t0 = time.perf_counter()
        r = pipe.process(t, frame)
        ms.append(1000 * (time.perf_counter() - t0))
        t_end = t
        screen_drops += len(r.screen_people)
        for v in r.people:
            if v.status == "ghost":
                ghosts.add(v.track.track_id)
            f = v.features
            fw.writerow({
                "t": f"{t:.2f}", "track": v.track.track_id, "status": v.status, "visible": int(v.visible),
                "score": f"{v.track.score:.2f}", "label": v.label or "", "state": v.state or "",
                "scale": f"{f.scale:.0f}" if f else "",
                "phone_in_hand": int(f.phone_in_hand) if f else "",
                "phone_near_face": int(f.phone_near_face) if f else "",
                "work_class": (f.work_class or "") if f else "",
                "work_distance": f"{f.work_distance:.2f}" if f and f.work_distance is not None else "",
                "facing_away": int(f.facing_away) if f else "",
                "face_visible": int(f.face_visible) if f else "",
                "speed": f"{f.speed:.2f}" if f else "",
                "motion": f"{pipe.verifier.last_motion.get(v.track.track_id, 0):.3f}",
            })  # fmt: skip

        draw_object_boxes(frame, r.objects)
        for box in r.screen_people.boxes:
            x1, y1, x2, y2 = box.astype(int)
            cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 0, 255), 1)
            cv2.putText(frame, "on screen", (x1 + 2, y1 + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 255), 1)
        draw_people(frame, r.people)
        small = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
        cv2.putText(small, f"t={t:5.1f}s", (10, size[1] - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        writer.write(small)
    writer.release()
    frames_csv.close()
    src.close()

    segments = pipe.finish(t_end)
    with open(out / f"{name}-segments.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["track", "state", "start", "end", "seconds"])
        for s in segments:
            w.writerow([s.track_id, s.state, fmt_s(s.start), fmt_s(s.end), fmt_s(s.duration)])
    cv2.imwrite(str(out / f"{name}-timeline.png"), timeline_image(segments, t_end, title=f"{name}: state per person"))

    totals = pipe.timeline.totals(segments)
    lines = [
        f"### {name} ({src.duration:.0f} s, {len(ms)} frames at {src.fps:g} fps)",
        "",
        f"- People: {len(totals)}; ghosts dropped: {len(ghosts)}"
        + (f" (IDs {', '.join(map(str, sorted(ghosts)))})" if ghosts else "")
        + f"; person boxes dropped as on-screen: {screen_drops} (box-frames)",
        f"- Pipeline: {np.median(ms):.0f} ms per frame median, {np.percentile(ms, 95):.0f} ms 95th percentile",
        "",
        "| ID | " + " | ".join(STATES) + " | Active share |",
        "|---|" + "---|" * len(STATES) + "---|",
    ]
    for tid, by_state in sorted(totals.items()):
        seen = sum(by_state.get(s, 0) for s in STATES)
        active = sum(by_state.get(s, 0) for s in ACTIVE_STATES)
        cells = " | ".join(f"{by_state.get(s, 0):.1f} s" for s in STATES)
        lines.append(f"| {tid} | {cells} | {100 * active / max(seen, 1e-6):.0f}% |")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--clips", nargs="+", default=DEFAULT_CLIPS)
    parser.add_argument("--size", default="s", choices=["n", "s", "m", "l", "x"])
    parser.add_argument("--backend", default="auto")
    parser.add_argument("--fps", type=float, default=None, help="processing rate (default: config)")
    parser.add_argument("--config", default=str(ROOT / "worker" / "config.yaml"))
    parser.add_argument("--out", default=str(ROOT / "outputs" / "activity"))
    args = parser.parse_args()

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    fps = args.fps or cfg["pipeline"]["process_fps"]
    weights = ROOT / "worker" / "weights"
    mp, md = cfg["models"]["pose"], cfg["models"]["detect"]
    pose = YoloPose(weights / f"yolo11{args.size}-pose.onnx", args.backend,
                    min_confidence=mp["min_confidence"], nms_iou=mp["nms_iou"])  # fmt: skip
    detect = YoloDetect(weights / f"yolo11{args.size}.onnx", args.backend, min_confidence=md["min_confidence"],
                        nms_iou=md["nms_iou"], classes=md.get("classes"))  # fmt: skip
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    sections = [
        f"# Activity run: yolo11{args.size} pose + detect on {pose.backend}, {fps:g} fps",
        "",
        f"Activity settings: {cfg.get('activity')}",
        f"Filter settings: {cfg.get('filters')}",
        "",
    ]
    for clip in args.clips:
        path = ROOT / clip if not Path(clip).is_absolute() else Path(clip)
        if not path.exists():
            print(f"skip {clip}: not found")
            continue
        section = run_clip(path, cfg, pose, detect, fps, out)
        print(section, flush=True)
        sections.append(section)
    (out / "summary.md").write_text("\n".join(sections), encoding="utf-8")
    print(f"saved videos, timelines, CSVs and summary.md in {out}")


if __name__ == "__main__":
    main()
