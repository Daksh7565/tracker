"""Measure double boxes and ID switches: the body model + tracker over clips, at several picture rates.

Run from the repo root:
    worker\\.venv\\Scripts\\python scripts\\measure_duplicates.py                 # every clip, size s
    worker\\.venv\\Scripts\\python scripts\\measure_duplicates.py --size m        # the size Colab runs

What it does (Open.md, task 3):
1. Runs the body model at 10 pictures a second on every clip, once, and keeps the results in
   outputs/duplicates/cache/, so later runs (after a tracker change) take seconds.
2. Pairs of boxes in the same picture that overlap: how far apart their shared body points are.
   pairs-<size>.csv has every pair; pairs-<clip>-<size>.jpg shows some, to check by eye.
3. Replays the tracker at 10 a second, 5 a second, and at uneven gaps like a phone camera
   (0.1-0.4 s), once per tracker variant, and counts per clip:
   - IDs: people the tracker confirmed;
   - doubles: pictures where two shown boxes are the same person (their body points coincide);
   - nested: pictures where one shown box lies mostly inside another (a real person in the
     background can do that too, so this counts more than doubles);
   - switches: a new ID confirmed within 0.75 box heights of a lost one, about its size (often the
     same person, but in a busy room it can be someone else: see revives-<size>.jpg);
   - grey: pictures where a lost (grey) box overlaps a shown one.
   summary-<size>.md has the tables; doubles-<clip>-<size>-<variant>.jpg shows the doubles found,
   revives-<size>.jpg every ID kept by body points (green the new box, red where they were last seen),
   and dropped-<clip>-<size>.jpg the boxes the double-box rule removed (green kept, red dropped):
   check those by eye, since "doubles" uses the same rule and can't judge it.

outputs/ is never committed: the clips show identifiable people.
"""

from __future__ import annotations

import argparse
import csv
import pickle
import random
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
import yaml

from vision.models import Detections, YoloPose
from vision.tracking import ByteTracker, TrackerConfig, TrackState
from vision.tracking.dedupe import VISIBLE, drop_same_person, point_distance, same_person
from vision.video import FileSource

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CLIPS = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "samples").glob("*.mp4")) + sorted(
    str(p.relative_to(ROOT)) for p in (ROOT / "sample video").glob("*.mp4")
)
RATE = 10.0  # the model runs at this rate; slower schedules are subsets of these pictures
SAME_PERSON = 0.1  # shared body points closer than this x the smaller box's height = one person
REVIVE = 0.2  # the same test between a new box and a track lost under a second ago
NEAR = 0.75  # for counting switches: a new ID this close to a lost one (x box height) is probably the same person

# Tracker variants to compare: overrides on top of the config's tracker section.
OFF = {"same_person_distance": 0.0, "revive_distance": 0.0}
VARIANTS: dict[str, dict] = {
    "before": OFF,
    "doubles": {**OFF, "same_person_distance": SAME_PERSON},
    "revive": {**OFF, "revive_distance": REVIVE},
    "both": {"same_person_distance": SAME_PERSON, "revive_distance": REVIVE},
}


def clip_id(path: Path) -> str:
    parts = path.stem.split("-")
    return parts[1] if parts[0] in ("pexels", "istockphoto") and len(parts) > 1 else path.stem


# ---------------------------------------------------------------- 1. the model, once per clip


@dataclass
class ClipRun:
    times: list[float]
    dets: list[Detections]
    fps: float
    width: int
    height: int


def run_model(path: Path, pose: YoloPose, cache: Path) -> ClipRun:
    if cache.exists():
        return pickle.loads(cache.read_bytes())
    src = FileSource(path, RATE)
    times, dets, started = [], [], time.perf_counter()
    for t, frame in src:
        times.append(t)
        dets.append(pose(frame))
    run = ClipRun(times, dets, src.native_fps, src.width, src.height)
    src.close()
    cache.write_bytes(pickle.dumps(run))
    print(f"  model: {len(times)} pictures in {time.perf_counter() - started:.0f} s", flush=True)
    return run


def grab(path: Path, t: float, fps: float) -> np.ndarray | None:
    cap = cv2.VideoCapture(str(path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, round(t * fps))
    ok, frame = cap.read()
    cap.release()
    return frame if ok else None


# ---------------------------------------------------------------- 2. pairs of boxes in one picture


def box_overlap(a: np.ndarray, b: np.ndarray) -> tuple[float, float]:
    """(IoU, share of the smaller box inside the other)."""
    iw = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    ih = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = iw * ih
    area_a, area_b = (a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])
    return inter / (area_a + area_b - inter + 1e-9), inter / (min(area_a, area_b) + 1e-9)


def pair_rows(clip: str, run: ClipRun) -> list[dict]:
    rows = []
    for t, d in zip(run.times, run.dets):
        for i in range(len(d)):
            for j in range(i + 1, len(d)):
                iou, inside = box_overlap(d.boxes[i], d.boxes[j])
                if inside < 0.3:
                    continue
                n, dist = point_distance(d.keypoints[i], d.keypoints[j], d.boxes[i], d.boxes[j])
                hi, lo = (i, j) if d.scores[i] >= d.scores[j] else (j, i)
                rows.append({
                    "clip": clip, "t": round(t, 2), "iou": round(iou, 3), "inside": round(inside, 3),
                    "shared_points": n, "distance": round(dist, 3) if np.isfinite(dist) else "",
                    "score_hi": round(float(d.scores[hi]), 3), "score_lo": round(float(d.scores[lo]), 3),
                    "box_hi": [round(float(v)) for v in d.boxes[hi]], "box_lo": [round(float(v)) for v in d.boxes[lo]],
                    "_k": (d.keypoints[hi], d.keypoints[lo]),
                })  # fmt: skip
    return rows


def tile(frame: np.ndarray, boxes: list, kpts: list, caption: str, size: int = 300) -> np.ndarray:
    """A crop around the boxes, the first box green, the second red, with a caption."""
    b = np.array(boxes, float)
    x1, y1 = b[:, :2].min(0)
    x2, y2 = b[:, 2:].max(0)
    pad = 0.1 * max(x2 - x1, y2 - y1)
    h, w = frame.shape[:2]
    x1, y1 = int(max(0, x1 - pad)), int(max(0, y1 - pad))
    x2, y2 = int(min(w, x2 + pad)), int(min(h, y2 + pad))
    img = frame.copy()
    for box, k, colour in zip(boxes, kpts, [(0, 200, 0), (0, 0, 230), (230, 120, 0)]):
        bx = [int(v) for v in box]
        cv2.rectangle(img, (bx[0], bx[1]), (bx[2], bx[3]), colour, 3)
        if k is not None:
            for x, y, v in k:
                if v >= VISIBLE:
                    cv2.circle(img, (int(x), int(y)), 5, colour, -1)
    crop = img[y1:y2, x1:x2]
    s = size / max(crop.shape[:2])
    crop = cv2.resize(crop, (max(1, int(crop.shape[1] * s)), max(1, int(crop.shape[0] * s))))
    out = np.zeros((size + 24, size, 3), np.uint8)
    out[: crop.shape[0], : crop.shape[1]] = crop
    cv2.putText(out, caption, (4, size + 17), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    return out


def sheet(tiles: list[np.ndarray], path: Path, cols: int = 4) -> None:
    if not tiles:
        return
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[i : i + cols]) for i in range(0, len(tiles), cols)]
    cv2.imwrite(str(path), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 80])


def dropped_sheet(path: Path, run: ClipRun, out: Path, limit: int = 16) -> int:
    """Every box the double-box rule removes, beside the box it kept. Returns how many were removed."""
    shots = []
    for t, d in zip(run.times, run.dets):
        kept = drop_same_person(d, SAME_PERSON)
        if len(kept) == len(d):
            continue
        for i in range(len(d)):
            if not any(np.array_equal(d.boxes[i], b) for b in kept.boxes):
                k = next(j for j in range(len(kept))  # the kept box it was the same person as
                         if same_person(d.keypoints[i], kept.keypoints[j], d.boxes[i], kept.boxes[j], SAME_PERSON))
                shots.append((t, kept.boxes[k], d.boxes[i], kept.keypoints[k], d.keypoints[i],
                              float(kept.scores[k]), float(d.scores[i])))  # fmt: skip
    pick = [shots[round(i)] for i in np.linspace(0, len(shots) - 1, min(limit, len(shots)))] if shots else []
    tiles = []
    for t, kb, db, kk, dk, ks, ds in pick:
        frame = grab(path, t, run.fps)
        if frame is not None:
            _, dist = point_distance(kk, dk, kb, db)
            tiles.append(tile(frame, [kb, db], [kk, dk], f"t={t:.1f} kept {ks:.2f} drop {ds:.2f} d={dist:.3f}"))
    sheet(tiles, out)
    return len(shots)


def pair_sheet(path: Path, run: ClipRun, rows: list[dict], out: Path, limit: int = 16) -> None:
    """Pairs spread over the range of distances, closest first."""
    rows = sorted((r for r in rows if r["distance"] != ""), key=lambda r: r["distance"])
    if not rows:
        return
    pick = [rows[round(i)] for i in np.linspace(0, len(rows) - 1, min(limit, len(rows)))]
    tiles = []
    for r in pick:
        frame = grab(path, r["t"], run.fps)
        if frame is not None:
            caption = f"t={r['t']:.1f} d={r['distance']:.3f} n={r['shared_points']} in={r['inside']:.2f}"
            tiles.append(tile(frame, [r["box_hi"], r["box_lo"]], list(r["_k"]), caption))
    sheet(tiles, out)


# ---------------------------------------------------------------- 3. the tracker at several rates


def schedules(n: int, seed: int = 7) -> dict[str, list[int]]:
    rng = random.Random(seed)
    uneven, i = [], 0
    while i < n:
        uneven.append(i)
        i += rng.choice([1, 1, 2, 2, 3, 4])  # 0.1-0.4 s apart, about 5 a second on average
    return {"10/s": list(range(n)), "5/s": list(range(0, n, 2)), "uneven": uneven}


@dataclass
class Counts:
    ids: int = 0
    doubles: int = 0
    nested: int = 0
    switches: int = 0
    grey: int = 0
    revived: int = 0
    double_shots: list = field(default_factory=list)  # (t, [box, box], [kpts, kpts], (id, id))
    revive_shots: list = field(default_factory=list)  # (t, [new box, last box], [kpts, kpts], id, gap)


def run_tracker(run: ClipRun, picks: list[int], cfg: TrackerConfig) -> Counts:
    tracker, c, ids = ByteTracker(cfg), Counts(), set()
    for i in picks:
        t, d = run.times[i], run.dets[i]
        last = {id(tr): (tr.det_box, tr.keypoints, tr.last_seen) for tr in tracker.tracks}
        r = tracker.update(d, t)
        for tr in r.revived:
            c.revived += 1
            box, kpts, seen = last[id(tr)]
            c.revive_shots.append((t, [tr.det_box, box], [tr.keypoints, kpts], tr.track_id, t - seen))
        shown = [tr for tr in r.tracks]
        ids.update(tr.track_id for tr in shown)
        double = nested = grey = False
        for a in range(len(shown)):
            for b in range(a + 1, len(shown)):
                ta, tb = shown[a], shown[b]
                _, inside = box_overlap(ta.box, tb.box)
                nested |= inside >= 0.8
                if inside >= 0.3 and ta.keypoints is not None and tb.keypoints is not None:
                    n, dist = point_distance(ta.keypoints, tb.keypoints, ta.box, tb.box)
                    if n >= 3 and dist < SAME_PERSON:
                        double = True
                        if len(c.double_shots) < 12:
                            c.double_shots.append((t, [ta.box, tb.box], [ta.keypoints, tb.keypoints],
                                                   (ta.track_id, tb.track_id)))  # fmt: skip
        for lost in r.lost:
            for tr in shown:
                iou, _ = box_overlap(lost.box, tr.box)
                grey |= iou >= 0.3
        for tr in r.new:
            bh = tr.box[3] - tr.box[1]
            for lost in (x for x in tracker.tracks if x.state == TrackState.LOST):
                lh = lost.box[3] - lost.box[1]
                dist = np.hypot(*(((tr.box[:2] + tr.box[2:]) - (lost.box[:2] + lost.box[2:])) / 2))
                if dist <= NEAR * max(bh, lh) and 0.5 <= bh / max(lh, 1.0) <= 2.0:
                    c.switches += 1
                    break
        c.doubles += double
        c.nested += nested
        c.grey += grey
    c.ids = len(ids)
    return c


# ---------------------------------------------------------------- main


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--clips", nargs="+", default=DEFAULT_CLIPS)
    parser.add_argument("--size", default="s", choices=["n", "s", "m", "l", "x"])
    parser.add_argument("--backend", default="auto")
    parser.add_argument("--config", default=str(ROOT / "worker" / "config.yaml"))
    parser.add_argument("--out", default=str(ROOT / "outputs" / "duplicates"))
    parser.add_argument("--no-sheets", action="store_true", help="skip the pictures (faster)")
    args = parser.parse_args()

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    out = Path(args.out)
    (out / "cache").mkdir(parents=True, exist_ok=True)
    pose_cfg = cfg["models"]["pose"]
    pose = None  # loaded only if a clip isn't cached yet

    all_pairs, results, paths, fps_of = [], [], {}, {}
    for clip in args.clips:
        path = ROOT / clip if not Path(clip).is_absolute() else Path(clip)
        if not path.exists():
            print(f"skip {clip}: not found")
            continue
        cid = clip_id(path)
        cache = out / "cache" / f"{cid}-{args.size}-nms{pose_cfg['nms_iou']}.pkl"
        print(f"{cid}", flush=True)
        if not cache.exists() and pose is None:
            pose = YoloPose(ROOT / "worker" / "weights" / f"yolo11{args.size}-pose.onnx", args.backend,
                            min_confidence=pose_cfg["min_confidence"], nms_iou=pose_cfg["nms_iou"])  # fmt: skip
            print(f"  model yolo11{args.size}-pose on {pose.backend}", flush=True)
        run = run_model(path, pose, cache)
        paths[cid], fps_of[cid] = path, run.fps

        rows = pair_rows(cid, run)
        all_pairs += rows
        if not args.no_sheets:
            pair_sheet(path, run, rows, out / f"pairs-{cid}-{args.size}.jpg")
            n = dropped_sheet(path, run, out / f"dropped-{cid}-{args.size}.jpg")
            print(f"  double-box rule removed {n} boxes in {len(run.times)} pictures", flush=True)

        for name, picks in schedules(len(run.times)).items():
            for variant, overrides in VARIANTS.items():
                tcfg = TrackerConfig.from_dict({**cfg["tracker"], **overrides})
                c = run_tracker(run, picks, tcfg)
                results.append((cid, name, variant, len(picks), c))
                if name == "10/s" and c.double_shots and not args.no_sheets:
                    tiles = []
                    for t, boxes, kpts, pair in c.double_shots:
                        frame = grab(path, t, run.fps)
                        if frame is not None:
                            tiles.append(tile(frame, boxes, kpts, f"t={t:.1f} IDs {pair[0]} and {pair[1]}"))
                    sheet(tiles, out / f"doubles-{cid}-{args.size}-{variant}.jpg")

    if not args.no_sheets:
        tiles = []
        for cid, rate, variant, _, c in results:
            if variant != "both":
                continue
            for t, boxes, kpts, tid, gap in c.revive_shots[:6]:
                frame = grab(paths[cid], t, fps_of[cid])
                if frame is not None:
                    tiles.append(tile(frame, boxes, kpts, f"{cid} {rate} t={t:.1f} ID {tid} after {gap:.1f} s"))
        sheet(tiles, out / f"revives-{args.size}.jpg")

    with (out / f"pairs-{args.size}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, [k for k in (all_pairs[0] if all_pairs else {}) if not k.startswith("_")],
                           extrasaction="ignore")  # fmt: skip
        w.writeheader()
        w.writerows(all_pairs)

    lines = [
        f"# Double boxes and ID switches: yolo11{args.size}-pose, nms_iou {pose_cfg['nms_iou']}",
        "",
        (f"Same person = at least 3 shared body points, median distance under {SAME_PERSON} x the smaller box's "
         f"height. Switch = a new ID within {NEAR} box heights of a lost one."),
        "",
        "| Clip | Rate | Variant | Pictures | IDs | Doubles | Nested | Switches | Grey on someone | IDs kept by body points |",
        "|---|---|---|---|---|---|---|---|---|---|",
        *[
            f"| {cid} | {rate} | {variant} | {n} | {c.ids} | {c.doubles} | {c.nested} | {c.switches} | {c.grey} | {c.revived} |"
            for cid, rate, variant, n, c in results
        ],
        "",
        "Totals:",
        "",
        "| Rate | Variant | IDs | Doubles | Nested | Switches | Grey on someone | IDs kept by body points |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for rate in ("10/s", "5/s", "uneven"):
        for variant in VARIANTS:
            cs = [c for _, r, v, _, c in results if r == rate and v == variant]
            lines.append(f"| {rate} | {variant} | {sum(c.ids for c in cs)} | {sum(c.doubles for c in cs)} | "
                         f"{sum(c.nested for c in cs)} | {sum(c.switches for c in cs)} | {sum(c.grey for c in cs)} | "
                         f"{sum(c.revived for c in cs)} |")
    (out / f"summary-{args.size}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"saved in {out}")


if __name__ == "__main__":
    main()
