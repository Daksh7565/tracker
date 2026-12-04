"""Speed test: every model size on every backend, on real frames from a sample clip.

Frames are decoded into memory first, so video decoding is not timed.
Times are medians over --runs frames, after --warmup untimed runs.

Run from the repo root:
    worker\\.venv\\Scripts\\python scripts\\benchmark.py --backends ort-cpu ov-cpu ov-gpu --label laptop
On Colab:
    python scripts/benchmark.py --backends ort-cuda --label colab-t4
"""

from __future__ import annotations

import argparse
import platform
import statistics
import subprocess
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from vision.models import YoloDetect, YoloPose

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = ROOT / "worker" / "weights"
DESK_CLASSES = ["cell phone", "laptop", "keyboard", "mouse", "tv"]
TARGET_FPS = 10  # processing rate from worker/config.yaml
DETECT_EVERY = 2  # object model runs every 2nd frame


def load_frames(clip: Path, count: int) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(clip))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    frames = []
    for idx in np.linspace(0, total - 1, count).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
        ok, frame = cap.read()
        if ok:
            frames.append(frame)
    cap.release()
    return frames


def device_names() -> str:
    names = [platform.processor() or platform.machine()]
    try:
        import openvino as ov

        core = ov.Core()
        names = [f"{d}: {core.get_property(d, 'FULL_DEVICE_NAME')}" for d in core.available_devices]
    except Exception:
        pass
    try:
        gpu = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, timeout=10
        )
        if gpu.returncode == 0 and gpu.stdout.strip():
            names.append(f"CUDA: {gpu.stdout.strip()}")
    except (OSError, subprocess.SubprocessError):
        pass
    return "; ".join(names)


def time_model(model, frames: list[np.ndarray], warmup: int) -> dict[str, float]:
    for frame in frames[:warmup]:
        model(frame)
    pre, inf, post = [], [], []
    for frame in frames:
        t0 = time.perf_counter()
        blob, lb = model.preprocess(frame)
        t1 = time.perf_counter()
        raw = model.infer(blob)
        t2 = time.perf_counter()
        model.postprocess(raw, lb)
        t3 = time.perf_counter()
        pre.append(t1 - t0), inf.append(t2 - t1), post.append(t3 - t2)
    ms = lambda xs: 1000 * statistics.median(xs)  # noqa: E731
    total = [a + b + c for a, b, c in zip(pre, inf, post)]
    return {"pre": ms(pre), "infer": ms(inf), "post": ms(post), "total": ms(total)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--backends", nargs="+", default=["ort-cpu", "ov-cpu", "ov-gpu"])
    parser.add_argument("--sizes", nargs="+", default=["n", "s", "m"])
    parser.add_argument("--clip", default="pexels-8449543-hd_1920_1080_25fps.mp4")
    parser.add_argument("--runs", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--label", default=platform.node() or "this-machine")
    args = parser.parse_args()

    frames = load_frames(ROOT / "samples" / args.clip, args.runs)
    rows, results = [], {}
    for size in args.sizes:
        for task, cls, kwargs in (("pose", YoloPose, {}), ("detect", YoloDetect, {"classes": DESK_CLASSES})):
            path = WEIGHTS / f"yolo11{size}{'-pose' if task == 'pose' else ''}.onnx"
            for backend in args.backends:
                name = f"yolo11{size} {task}"
                try:
                    t = time_model(cls(path, backend, **kwargs), frames, args.warmup)
                except Exception as exc:  # a backend may be missing on this machine
                    rows.append(f"| {name} | {backend} | failed: {str(exc).splitlines()[0][:60]} | | | | |")
                    print(rows[-1])
                    continue
                results[(size, task, backend)] = t["total"]
                rows.append(
                    f"| {name} | {backend} | {t['pre']:.1f} | {t['infer']:.1f} | {t['post']:.1f} "
                    f"| {t['total']:.1f} | {1000 / t['total']:.0f} |"
                )
                print(rows[-1], flush=True)

    plan = []
    for size in args.sizes:
        for backend in args.backends:
            pose, det = results.get((size, "pose", backend)), results.get((size, "detect", backend))
            if pose is None or det is None:
                continue
            per_frame = pose + det / DETECT_EVERY
            fps = 1000 / per_frame
            verdict = "yes" if fps >= TARGET_FPS else "no"
            plan.append(f"| yolo11{size} | {backend} | {per_frame:.1f} | {fps:.1f} | {verdict} |")

    report = "\n".join(
        [
            f"# Model speed: {args.label}",
            "",
            f"{datetime.now():%Y-%m-%d %H:%M} · devices: {device_names()}",
            f"Clip `{args.clip}` (1920x1080), {len(frames)} timed frames, medians, model input 640x640.",
            "",
            "## Per model (ms per frame)",
            "",
            "| Model | Backend | Pre | Infer | Post | Total | Max fps |",
            "|---|---|---|---|---|---|---|",
            *rows,
            "",
            f"## Full pipeline: pose every frame + objects every {DETECT_EVERY}nd frame (target {TARGET_FPS} fps)",
            "",
            "| Size | Backend | ms per frame | Max fps | Meets target |",
            "|---|---|---|---|---|",
            *plan,
            "",
        ]
    )
    out = ROOT / "outputs" / f"benchmark-{args.label}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print("\n" + report + f"\nsaved {out}")


if __name__ == "__main__":
    main()
