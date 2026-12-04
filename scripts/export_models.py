"""Download YOLO11 weights and export them to ONNX in worker/weights/.

Run from the repo root with the worker environment:
    worker\\.venv\\Scripts\\python scripts\\export_models.py               # sizes n, s, m
    worker\\.venv\\Scripts\\python scripts\\export_models.py --sizes m

Exports are FP32, fixed 640 x 640 input, batch 1, no NMS inside (we do NMS ourselves).
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from ultralytics import YOLO

WEIGHTS = Path(__file__).resolve().parents[1] / "worker" / "weights"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sizes", nargs="+", default=["n", "s", "m"], choices=["n", "s", "m", "l", "x"])
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--force", action="store_true", help="re-export even if the .onnx exists")
    args = parser.parse_args()

    WEIGHTS.mkdir(parents=True, exist_ok=True)
    os.chdir(WEIGHTS)  # Ultralytics downloads .pt files into the current folder
    for size in args.sizes:
        for task in ("-pose", ""):
            name = f"yolo11{size}{task}"
            onnx_path = WEIGHTS / f"{name}.onnx"
            if onnx_path.exists() and not args.force:
                print(f"skip   {onnx_path.name} (exists)")
                continue
            model = YOLO(f"{name}.pt")
            model.export(format="onnx", imgsz=args.imgsz, dynamic=False, simplify=True, nms=False)
            print(f"wrote  {onnx_path.name}  {onnx_path.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
