"""Run the full worker pipeline on video files, with no backend: models, tracker, activity, time segments.

Run from the repo root:
    worker\\.venv\\Scripts\\python scripts\\run_offline.py                          # default clips
    worker\\.venv\\Scripts\\python scripts\\run_offline.py --clips "sample video\\x.mp4" --size m

    worker\\.venv\\Scripts\\python scripts\\run_offline.py --gallery outputs\\gallery   # keep known faces between runs

Outputs in outputs/activity/, per clip:
    <clip>.mp4             annotated video (box colour = state; "(phone?)" = this frame's raw label)
    <clip>-timeline.png    one bar per person across the clip
    <clip>-faces.jpg       the face thumbnail of every person found
    <clip>-segments.csv    person, track, state, start, end, seconds
    <clip>-frames.csv      every frame's features per track (for tuning thresholds)
and summary.md with time per state per person.

Without --gallery every clip starts with nobody known. Face data is biometric: outputs/ is never committed.
"""

from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

import cv2
import numpy as np
import yaml

from vision.activity import ACTIVE_STATES, STATES, merge_by_person
from vision.draw import draw_object_boxes, draw_people, timeline_image
from vision.faces import FaceParams, FaceReader, Gallery, IdentityManager, IdentityParams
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
    "person", "faces",
]  # fmt: skip


def clip_id(path: Path) -> str:
    """pexels-8449543-hd_1920... -> 8449543; other names are kept as they are."""
    parts = path.stem.split("-")
    return parts[1] if parts[0] in ("pexels", "istockphoto") and len(parts) > 1 else path.stem


def fmt_s(x: float) -> str:
    return f"{x:.1f}"


class TimedReader:
    """Wraps the face reader to measure its cost."""

    def __init__(self, reader: FaceReader) -> None:
        self.reader, self.ms, self.found = reader, [], 0

    def __call__(self, frame, kpts, box):
        t0 = time.perf_counter()
        face = self.reader(frame, kpts, box)
        self.ms.append(1000 * (time.perf_counter() - t0))
        self.found += face is not None
        return face


def faces_sheet(gallery: Gallery, ids: list[str]) -> np.ndarray | None:
    tiles = []
    for pid in ids:
        p = gallery.persons[pid]
        thumb = p.thumbnail if p.thumbnail is not None else np.zeros((112, 112, 3), np.uint8)
        tile = cv2.resize(thumb, (112, 112))
        tile = cv2.copyMakeBorder(tile, 0, 24, 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        cv2.putText(tile, p.label, (4, 130), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        tiles.append(tile)
    return np.hstack(tiles) if tiles else None


def run_clip(path: Path, cfg: dict, pose: YoloPose, detect: YoloDetect, fps: float, out: Path, gallery, reader) -> str:
    src = FileSource(path, fps)
    identity = IdentityManager(reader, gallery, IdentityParams.from_dict(cfg.get("faces", {}))) if reader else None
    known_before = set(gallery.persons) if gallery is not None else set()
    pipe = Pipeline(cfg, pose, detect, identity)
    name = clip_id(path)
    scale = OUT_WIDTH / src.width
    size = (OUT_WIDTH, int(round(src.height * scale / 2) * 2))
    writer = cv2.VideoWriter(str(out / f"{name}.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), src.fps, size)
    frames_csv = open(out / f"{name}-frames.csv", "w", newline="", encoding="utf-8")
    fw = csv.DictWriter(frames_csv, FRAME_FIELDS)
    fw.writeheader()
    ms, screen_drops, ghosts, t_end = [], 0, set(), 0.0
    if reader:
        reader.ms, reader.found = [], 0

    for t, frame in src:
        t0 = time.perf_counter()
        r = pipe.process(t, frame)
        ms.append(1000 * (time.perf_counter() - t0))
        t_end = t
        screen_drops += len(r.screen_people)
        for d in r.identified:
            how = "new" if d.new else "matched"
            print(f"  t={t:5.1f}s  ID {d.track_id} -> {d.label} ({how}, cosine {d.score:.2f})")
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
                "person": v.person or "",
                "faces": identity.faces_seen(v.track.track_id) if identity else "",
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
    owner = identity.owner if identity else {}
    labels = {pid: p.label for pid, p in gallery.persons.items()} if gallery is not None else {}
    psegs = merge_by_person(segments, owner)
    row = lambda s: labels[s.person] if s.person else f"Unidentified (ID {s.track_id})"  # noqa: E731
    with open(out / f"{name}-segments.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["person", "track", "state", "start", "end", "seconds"])
        for s in psegs:
            w.writerow([labels.get(s.person, "unidentified"), s.track_id, s.state, fmt_s(s.start), fmt_s(s.end),
                        fmt_s(s.duration)])  # fmt: skip
    cv2.imwrite(str(out / f"{name}-timeline.png"),
                timeline_image(psegs, t_end, title=f"{name}: state per person", key=row))  # fmt: skip

    totals: dict[str, dict[str, float]] = {}
    for s in psegs:
        key = labels[s.person] if s.person else "Unidentified"
        totals.setdefault(key, {}).setdefault(s.state, 0.0)
        totals[key][s.state] += s.duration
    persons_here = sorted({s.person for s in psegs if s.person}, key=lambda pid: labels[pid])
    lines = [
        f"### {name} ({src.duration:.0f} s, {len(ms)} frames at {src.fps:g} fps)",
        "",
        f"- People: {len(persons_here)} identified"
        + (f" ({sum(pid in known_before for pid in persons_here)} already in the gallery)" if known_before else "")
        + f"; unidentified tracks: {len({s.track_id for s in psegs if not s.person})}"
        + f"; ghosts dropped: {len(ghosts)}; person boxes dropped as on-screen: {screen_drops} (box-frames)",
        f"- Pipeline: {np.median(ms):.0f} ms per frame median, {np.percentile(ms, 95):.0f} ms 95th percentile",
    ]
    if reader and reader.ms:
        lines.append(f"- Face checks: {len(reader.ms)}, a face found in {reader.found}; "
                     f"{np.median(reader.ms):.0f} ms each (median)")  # fmt: skip
    if identity and identity.decisions:
        lines.append("- Face decisions: " + "; ".join(
            f"ID {d.track_id} -> {d.label} at {d.t:.1f} s ({'new' if d.new else f'matched, cosine {d.score:.2f}'})"
            for d in identity.decisions))  # fmt: skip
    lines += ["", "| Person | " + " | ".join(STATES) + " | Active share |", "|---|" + "---|" * len(STATES) + "---|"]
    for key in sorted(totals, key=lambda k: (k == "Unidentified", len(k), k)):
        by_state = totals[key]
        seen = sum(by_state.get(s, 0) for s in STATES)
        active = sum(by_state.get(s, 0) for s in ACTIVE_STATES)
        cells = " | ".join(f"{by_state.get(s, 0):.1f} s" for s in STATES)
        lines.append(f"| {key} | {cells} | {100 * active / max(seen, 1e-6):.0f}% |")
    lines.append("")
    if gallery is not None and persons_here:
        sheet = faces_sheet(gallery, persons_here)
        cv2.imwrite(str(out / f"{name}-faces.jpg"), sheet)
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--clips", nargs="+", default=DEFAULT_CLIPS)
    parser.add_argument("--size", default="s", choices=["n", "s", "m", "l", "x"])
    parser.add_argument("--backend", default="auto")
    parser.add_argument("--fps", type=float, default=None, help="processing rate (default: config)")
    parser.add_argument("--config", default=str(ROOT / "worker" / "config.yaml"))
    parser.add_argument("--out", default=str(ROOT / "outputs" / "activity"))
    parser.add_argument("--gallery", default=None, help="folder to load and save known faces (default: none)")
    parser.add_argument("--no-faces", action="store_true", help="skip face re-ID")
    args = parser.parse_args()

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    fps = args.fps or cfg["pipeline"]["process_fps"]
    weights = ROOT / "worker" / "weights"
    mp, md = cfg["models"]["pose"], cfg["models"]["detect"]
    pose = YoloPose(weights / f"yolo11{args.size}-pose.onnx", args.backend,
                    min_confidence=mp["min_confidence"], nms_iou=mp["nms_iou"])  # fmt: skip
    detect = YoloDetect(weights / f"yolo11{args.size}.onnx", args.backend, min_confidence=md["min_confidence"],
                        nms_iou=md["nms_iou"], classes=md.get("classes"))  # fmt: skip
    reader = None
    if not args.no_faces:
        fc = cfg.get("faces", {})
        reader = TimedReader(FaceReader(weights / fc.get("detector", "face_detection_yunet_2023mar.onnx"),
                                        weights / fc.get("recognizer", "face_recognition_sface_2021dec.onnx"),
                                        FaceParams.from_dict(fc)))  # fmt: skip
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    max_faces = cfg.get("faces", {}).get("gallery_max_per_person", 10)
    shared = Gallery.load(args.gallery, max_faces) if args.gallery else None
    sections = [
        f"# Activity run: yolo11{args.size} pose + detect on {pose.backend}, {fps:g} fps"
        + ("" if reader else ", faces off"),
        "",
        f"Activity settings: {cfg.get('activity')}",
        f"Filter settings: {cfg.get('filters')}",
        f"Face settings: {cfg.get('faces')}" if reader else "",
        f"Gallery: {args.gallery} ({len(shared)} people at the start)" if args.gallery else "Gallery: fresh per clip",
        "",
    ]
    for clip in args.clips:
        path = ROOT / clip if not Path(clip).is_absolute() else Path(clip)
        if not path.exists():
            print(f"skip {clip}: not found")
            continue
        gallery = shared if shared is not None else (Gallery(max_faces) if reader else None)
        section = run_clip(path, cfg, pose, detect, fps, out, gallery, reader)
        print(section, flush=True)
        sections.append(section)
        if shared is not None:
            shared.save(args.gallery)
    (out / "summary.md").write_text("\n".join(sections), encoding="utf-8")
    print(f"saved videos, timelines, CSVs and summary.md in {out}")


if __name__ == "__main__":
    main()
