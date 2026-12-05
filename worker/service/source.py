"""The reader thread: plays a source at real speed and keeps only the newest frame.

The pipeline takes whatever frame is newest when it is ready, so a slow step never makes the lag
build up (docs/ARCHITECTURE.md section 4). Timestamps:
- video files: the video's own time (frame number / fps), so repeated runs give the same numbers.
  The file is played at real speed, so video time and the clock move together. With `loop`,
  time keeps counting up across replays.
- RTSP cameras (later): seconds since the start, from the clock. Not tested in phase 1.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import cv2
import numpy as np


def resolve_uri(source_type: str, uri: str, video_dir: str | Path) -> str:
    """A relative file path is looked up in `video_dir`, so one camera works on the laptop and on Colab."""
    if source_type != "file":
        return uri
    p = Path(uri)
    return str(p if p.is_absolute() else Path(video_dir) / p)


VIDEO_TYPES = (".mp4", ".avi", ".mov", ".mkv", ".m4v", ".webm")


def list_videos(video_dir: str | Path, limit: int = 1000) -> list[str]:
    """Video files under `video_dir` (subfolders included), as paths relative to it with / separators.

    The Cameras page offers these, so a camera's path always matches a file the worker can play.
    """
    root = Path(video_dir)
    if not root.is_dir():
        return []
    found = []
    for p in root.rglob("*"):
        rel = p.relative_to(root)
        if p.suffix.lower() in VIDEO_TYPES and not any(part.startswith(".") for part in rel.parts) and p.is_file():
            found.append(rel.as_posix())
    return sorted(found, key=str.lower)[:limit]


class RealtimeSource:
    def __init__(self, uri: str, process_fps: float, live: bool = False, loop: bool = False) -> None:
        self.uri, self.live, self.loop = uri, live, loop
        if not live and not Path(uri).exists():
            raise FileNotFoundError(f"video not found: {uri}")
        self._cap = cv2.VideoCapture(uri)
        if not self._cap.isOpened():
            raise OSError(f"cannot open {uri}")
        self.native_fps = self._cap.get(cv2.CAP_PROP_FPS) or 25.0
        frames = int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.duration = frames / self.native_fps if frames > 0 and not live else None
        self.step = 1.0 / process_fps
        self._cond = threading.Condition()
        self._latest: tuple[float, np.ndarray] | None = None
        self._stop = False
        self.ended = False  # the file ran out (never with loop)
        self.error: str | None = None
        self.frames_read = 0
        self._thread = threading.Thread(target=self._run, name="reader", daemon=True)

    def start(self) -> None:
        self._t0 = time.monotonic()
        self._thread.start()

    def stop(self) -> None:
        with self._cond:
            self._stop = True
            self._cond.notify_all()
        self._thread.join(timeout=5)
        self._cap.release()

    def read(self, timeout: float = 1.0) -> tuple[float, np.ndarray] | None:
        """The newest frame not handed out yet; None on timeout or when the source has ended."""
        with self._cond:
            if self._latest is None and not (self.ended or self._stop):
                self._cond.wait(timeout)
            item, self._latest = self._latest, None
            return item

    def _run(self) -> None:
        index, offset, next_t = 0, 0.0, 0.0
        try:
            while not self._stop:
                if not self._cap.grab():
                    if self.loop and not self.live and index > 0:
                        offset += index / self.native_fps
                        index = 0
                        self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        continue
                    break
                if self.live:
                    t = time.monotonic() - self._t0
                else:
                    t = offset + index / self.native_fps
                    ahead = t - (time.monotonic() - self._t0)
                    if ahead > 0:  # play at real speed, never faster
                        time.sleep(ahead)
                index += 1
                if t + 1e-6 < next_t:  # only decode the frames the pipeline can use
                    continue
                # A steady schedule, as in vision/video.py: 10 a second from a 25 fps file means frames
                # 0.12 and 0.08 s apart. (Counting from the frame picked would give every 3rd: 8.3 a second.)
                next_t += self.step
                if next_t < t:  # fell behind (a live camera stalled): start again from now, no burst
                    next_t = t + self.step
                ok, frame = self._cap.retrieve()
                if ok:
                    with self._cond:
                        self._latest = (t, frame)
                        self.frames_read += 1
                        self._cond.notify_all()
        except Exception as e:  # a broken file or stream: the session reports it
            self.error = str(e)
        finally:
            with self._cond:
                self.ended = True
                self._cond.notify_all()
