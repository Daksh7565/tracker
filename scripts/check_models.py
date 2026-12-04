"""Check our ONNX pre/post-processing against Ultralytics' own pipeline, and save annotated frames.

For each test frame, both pipelines run the same .onnx file. Every Ultralytics detection should
have a match in ours (same class, IoU >= 0.95), with near-identical boxes and body points.

Run from the repo root:
    worker\\.venv\\Scripts\\python scripts\\check_models.py --size n --backend ov-cpu
"""

from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

from vision.draw import draw_objects, draw_pose
from vision.models import YoloDetect, YoloPose

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = ROOT / "worker" / "weights"
DEFAULT_CLIPS = [  # still-camera clips + the phone close-up (see samples/SOURCES.md)
    "pexels-9883925-hd_1920_1080_30fps.mp4",
    "pexels-14084529-hd_1920_1080_25fps.mp4",
    "pexels-8449543-hd_1920_1080_25fps.mp4",
    "pexels-3253209-hd_1920_1080_25fps.mp4",
    "pexels-7581202-hd_1920_1080_30fps.mp4",
]
DESK_CLASSES = ["cell phone", "laptop", "keyboard", "mouse", "tv"]


def read_frame(clip: Path, at: float) -> np.ndarray:
    cap = cv2.VideoCapture(str(clip))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) * at))
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise RuntimeError(f"could not read a frame from {clip}")
    return frame


def iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)))
    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = (x2 - x1).clip(0) * (y2 - y1).clip(0)
    area = lambda r: (r[:, 2] - r[:, 0]) * (r[:, 3] - r[:, 1])  # noqa: E731
    return inter / (area(a)[:, None] + area(b)[None, :] - inter + 1e-9)


def compare(ours, ref_boxes, ref_cls, ref_kpts=None, min_iou: float = 0.95) -> dict:
    """Match each reference detection to ours; report misses and the largest differences."""
    ious = iou_matrix(ref_boxes, ours.boxes)
    matched, box_diff, kpt_diff = 0, 0.0, 0.0
    for i in range(len(ref_boxes)):
        if ious.shape[1] == 0:
            break
        j = int(ious[i].argmax())
        if ious[i, j] >= min_iou and ours.class_ids[j] == ref_cls[i]:
            matched += 1
            box_diff = max(box_diff, float(np.abs(ours.boxes[j] - ref_boxes[i]).max()))
            if ref_kpts is not None:
                vis = ref_kpts[i, :, 2] >= 0.5
                if vis.any():
                    kpt_diff = max(kpt_diff, float(np.abs(ours.keypoints[j, vis, :2] - ref_kpts[i, vis, :2]).max()))
    return {"ref": len(ref_boxes), "ours": len(ours), "matched": matched, "box_px": box_diff, "kpt_px": kpt_diff}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--size", default="n", choices=["n", "s", "m", "l", "x"])
    parser.add_argument("--backend", default="auto")
    parser.add_argument("--dir", default=str(ROOT / "samples"), help="folder holding the clips")
    parser.add_argument("--clips", nargs="+", default=DEFAULT_CLIPS)
    parser.add_argument("--at", type=float, default=0.5, help="where in each clip to take the frame (0..1)")
    parser.add_argument(
        "--min-iou", type=float, default=0.95,
        help="box overlap that counts as the same detection; use 0.85 for FP16 backends (ov-gpu)",
    )  # fmt: skip
    parser.add_argument("--out", default=str(ROOT / "outputs" / "check"))
    args = parser.parse_args()

    pose_path, det_path = WEIGHTS / f"yolo11{args.size}-pose.onnx", WEIGHTS / f"yolo11{args.size}.onnx"
    pose_all, det_all = YoloPose(pose_path, args.backend), YoloDetect(det_path, args.backend)
    det_desk = YoloDetect(det_path, args.backend, classes=DESK_CLASSES)
    ref_pose, ref_det = YOLO(str(pose_path), task="pose"), YOLO(str(det_path), task="detect")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    print(f"model size {args.size}, our backend {pose_all.backend}; reference = Ultralytics on the same .onnx\n")

    all_ok = True
    for name in args.clips:
        frame = read_frame(Path(args.dir) / name, args.at)
        kw = dict(imgsz=640, conf=0.25, iou=0.7, verbose=False)
        rp, rd = ref_pose.predict(frame, **kw)[0], ref_det.predict(frame, **kw)[0]
        p = compare(
            pose_all(frame), rp.boxes.xyxy.numpy(), rp.boxes.cls.numpy().astype(int),
            rp.keypoints.data.numpy(), args.min_iou,
        )  # fmt: skip
        d = compare(det_all(frame), rd.boxes.xyxy.numpy(), rd.boxes.cls.numpy().astype(int), None, args.min_iou)
        ok = p["matched"] == p["ref"] == p["ours"] and d["matched"] == d["ref"] == d["ours"]
        all_ok &= ok
        clip_id = name.split("-")[1] if "-" in name else Path(name).stem
        print(
            f"{clip_id:>9}  pose: {p['matched']}/{p['ref']} matched (ours {p['ours']}), "
            f"max box diff {p['box_px']:.2f}px, max point diff {p['kpt_px']:.2f}px | "
            f"detect: {d['matched']}/{d['ref']} matched (ours {d['ours']}), max box diff {d['box_px']:.2f}px"
            f"  {'OK' if ok else 'MISMATCH'}"
        )
        annotated = draw_objects(draw_pose(frame.copy(), pose_all(frame)), det_desk(frame))
        cv2.imwrite(str(out / f"{clip_id}-{args.size}.jpg"), annotated, [cv2.IMWRITE_JPEG_QUALITY, 85])

    print(f"\n{'ALL MATCH' if all_ok else 'SOME MISMATCHES'} - annotated frames in {out}")


if __name__ == "__main__":
    main()
