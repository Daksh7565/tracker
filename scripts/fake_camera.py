"""Turn a video into a fake camera for Chromium, for the phone camera browser test (plan step 7d).

Chromium plays an MJPEG file (JPEG pictures one after another) as its camera when started with
--use-file-for-fake-video-capture, so the test switches on no real camera. Run from the repo root:
    worker\\.venv\\Scripts\\python scripts\\fake_camera.py
    worker\\.venv\\Scripts\\python scripts\\fake_camera.py --clip samples\\x.mp4 --out outputs\\x.mjpeg --frames 600

The default is 300 pictures (12 s of the 25 fps clip) at 1280 x 720; Chromium loops it. outputs/ is never committed.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--clip", type=Path, default=ROOT / "samples/pexels-8449543-hd_1920_1080_25fps.mp4")
    p.add_argument("--out", type=Path, default=ROOT / "outputs/phone-camera/fake-camera.mjpeg")
    p.add_argument("--frames", type=int, default=300)
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    a = p.parse_args()

    cap = cv2.VideoCapture(str(a.clip))
    if not cap.isOpened():
        raise SystemExit(f"Can't open {a.clip}")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with a.out.open("wb") as out:
        while n < a.frames:
            ok, frame = cap.read()
            if not ok:
                break
            frame = cv2.resize(frame, (a.width, a.height), interpolation=cv2.INTER_AREA)
            out.write(cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes())
            n += 1
    cap.release()
    if n == 0:
        raise SystemExit(f"No pictures read from {a.clip}")
    print(f"{n} pictures, {a.width} x {a.height}, written to {a.out}")


if __name__ == "__main__":
    main()
