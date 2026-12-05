"""Make a test clip where people "leave" and "come back": part of the frame is blanked for a while.

Used to test face re-ID until a real clip of someone leaving and returning exists.
Blanking longer than the tracker's grace period (5 s) makes the person away; when the area is
shown again they get a new track, and face re-ID must give them their old Person N.

Run from the repo root:
    worker\\.venv\\Scripts\\python scripts\\make_leave_return_clip.py samples\\pexels-8449543-hd_1920_1080_25fps.mp4 ^
        --hide 6 13 --region 0 0 1 1 --out outputs\\test-clips\\8449543-all-leave.mp4

--region is x1 y1 x2 y2 as fractions of the frame (0 0 1 1 = everything).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import cv2


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("clip")
    parser.add_argument("--hide", nargs=2, type=float, metavar=("START", "END"), required=True, help="seconds")
    parser.add_argument("--region", nargs=4, type=float, default=[0, 0, 1, 1], metavar=("X1", "Y1", "X2", "Y2"))
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    cap = cv2.VideoCapture(args.clip)
    fps = cap.get(cv2.CAP_PROP_FPS)
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    x1, y1, x2, y2 = (int(v * s) for v, s in zip(args.region, (w, h, w, h)))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(args.out, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    i = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if args.hide[0] <= i / fps < args.hide[1]:
            frame[y1:y2, x1:x2] = 114  # plain grey: nobody there
        writer.write(frame)
        i += 1
    writer.release()
    print(f"wrote {args.out}: {i / fps:.1f} s, region {x1},{y1}-{x2},{y2} hidden {args.hide[0]:g}-{args.hide[1]:g} s")


if __name__ == "__main__":
    main()
