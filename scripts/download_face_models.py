"""Download the face models from OpenCV Zoo into worker/weights/.

    YuNet (face finding + 5 landmarks), MIT licence
    SFace (128-number face fingerprint), Apache 2.0 licence

Run from the repo root:
    worker\\.venv\\Scripts\\python scripts\\download_face_models.py
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = ROOT / "worker" / "weights"
BASE = "https://github.com/opencv/opencv_zoo/raw/main/models"
MODELS = {
    "face_detection_yunet_2023mar.onnx": f"{BASE}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx": f"{BASE}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}


def check(name: str, path: Path) -> None:
    """Load the file with OpenCV, so a broken download (e.g. a Git LFS pointer) fails loudly."""
    if "yunet" in name:
        cv2.FaceDetectorYN.create(str(path), "", (320, 320))
    else:
        cv2.FaceRecognizerSF.create(str(path), "")


def main() -> None:
    WEIGHTS.mkdir(parents=True, exist_ok=True)
    for name, url in MODELS.items():
        path = WEIGHTS / name
        if not path.exists():
            print(f"downloading {name} ...", flush=True)
            tmp = path.with_suffix(".part")
            urllib.request.urlretrieve(url, tmp)
            tmp.replace(path)
        try:
            check(name, path)
        except cv2.error as e:
            path.unlink()
            sys.exit(f"{name} did not load ({e}); deleted it, try again")
        print(f"ok  {name}  {path.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
