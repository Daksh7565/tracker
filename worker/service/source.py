"""The reader thread: plays a source at real speed and keeps only the newest frame.

The pipeline takes whatever frame is newest when it is ready, so a slow step never makes the lag
build up (docs/ARCHITECTURE.md section 4). Timestamps:
- video files: the video's own time (frame number / fps), so repeated runs give the same numbers.
  The file is played at real speed, so video time and the clock move together. With `loop`,
  time keeps counting up across replays.
- live sources (a camera on this computer, RTSP): seconds since the start, from the clock.

A live source that stops sending pictures is opened again; if no new picture comes for
`stall_seconds` the source ends with an error. "No new picture" includes the same picture over and
over: OBS's Virtual Camera sends a still placeholder when OBS isn't feeding it, whereas a real
camera's noise changes every frame.
"""

from __future__ import annotations

import re
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np


def resolve_uri(source_type: str, uri: str, video_dir: str | Path) -> str:
    """A relative file path is looked up in `video_dir`, so one camera works on the laptop and on Colab."""
    if source_type != "file":
        return uri
    p = Path(uri)
    return str(p if p.is_absolute() else Path(video_dir) / p)


_OBS_HINT = "; in OBS, click Start Virtual Camera"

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


# -- cameras plugged into this computer ---------------------------------------------------------------


def _camera_api() -> int:
    if sys.platform == "win32":
        return cv2.CAP_DSHOW  # OBS Virtual Camera and phone-as-webcam apps (Iriun) are DirectShow only
    return cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_V4L2


def _cameras() -> list[tuple[str, int]]:
    """(name, index) of each camera; a repeated name gets a number: "USB Camera", "USB Camera (2)".

    Only reads the names: no camera is switched on. Empty where the listing package is missing.
    """
    try:
        from cv2_enumerate_cameras import enumerate_cameras
    except ImportError:
        return []
    seen: dict[str, int] = {}
    found = []
    for c in enumerate_cameras(_camera_api()):
        base = (c.name or f"Camera {c.index}")[:190]
        n = seen[base] = seen.get(base, 0) + 1
        found.append((base if n == 1 else f"{base} ({n})", c.index))
    return found


def list_devices(limit: int = 50) -> list[str]:
    """The cameras plugged into this computer, by name, for the Cameras page. None on Colab."""
    return [name for name, _ in _cameras()][:limit]


def open_device(name: str, width: int = 1280, height: int = 720) -> cv2.VideoCapture:
    """Open a camera by its name. The number behind a name can change when cameras are plugged in."""
    cams = dict(_cameras())
    if name not in cams:
        has = ", ".join(repr(n) for n in cams) or "none"
        raise OSError(f"camera {name!r} is not connected to this computer (it has: {has})")
    cap = cv2.VideoCapture(cams[name], _camera_api())
    if not cap.isOpened():
        cap.release()
        raise OSError(f"cannot open camera {name!r}: another app may be using it")
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))  # most USB webcams give 720p at 30 fps only as MJPG
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)  # faces need the detail; the models shrink it anyway
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    if not cap.grab():
        cap.release()
        raise OSError(f"camera {name!r} opened but sends no pictures: another app may be using it")
    return cap


def hide_password(uri: str) -> str:
    """rtsp://user:pass@host/... -> rtsp://host/... for logs and messages."""
    return re.sub(r"//[^/@]*@", "//", uri)


class BrowserSource:
    """A browser camera: JPEG pictures a dashboard sends through the backend, newest only.

    It asks for the next picture (`request`) as the pipeline takes one, so the next is on its way while
    this one is processed, and the backend never sends more than the pipeline uses. It asks again after
    `ask_again` seconds with nothing, in case a request was lost (a reconnect). No picture for
    `stall_seconds` ends the source with an error. Times are seconds since the start, from the clock,
    taken when each picture arrives.
    """

    live = True
    duration = None

    def __init__(self, label: str, request: Callable[[], None], stall_seconds: float = 10.0,
                 ask_again: float = 1.0) -> None:  # fmt: skip
        self.label, self._request = label, request
        self.stall_seconds, self.ask_again = stall_seconds, ask_again
        self._cond = threading.Condition()
        self._latest: tuple[float, bytes] | None = None
        self._stop = False
        self.ended = False
        self.error: str | None = None
        self.frames_read = 0
        self._t0 = self._last = self._asked = time.monotonic()
        self._received = self._replaced = 0  # for the stats line, since it was last written
        self._arrive_s: list[float] = []  # seconds from asking to the picture's arrival

    def start(self) -> None:
        self._t0 = self._last = self._asked = time.monotonic()
        self._request()

    def push(self, jpeg: bytes) -> None:
        """A picture from the backend (called from the connection's thread)."""
        with self._cond:
            if not self._stop:
                self._last = time.monotonic()
                self._received += 1
                self._replaced += self._latest is not None
                self._arrive_s.append(self._last - self._asked)
                self._latest = (self._last - self._t0, jpeg)
                self._cond.notify_all()

    def stats_text(self) -> str:
        """Pictures since the last call, for the worker's stats line; then starts counting again."""
        with self._cond:
            got, replaced, arrive = self._received, self._replaced, sorted(self._arrive_s)
            self._received = self._replaced = 0
            self._arrive_s = []
        text = f"phone pictures: {got} received, {replaced} replaced by a newer one before use"
        if arrive:
            text += f", each arriving {1000 * arrive[len(arrive) // 2]:.0f} ms after it was asked for (median)"
        return text

    def stop(self) -> None:
        with self._cond:
            self._stop = True
            self._cond.notify_all()

    def read(self, timeout: float = 1.0) -> tuple[float, np.ndarray] | None:
        """The newest picture not handed out yet, decoded; None on timeout, a broken picture, or the end."""
        end = time.monotonic() + timeout
        with self._cond:
            while self._latest is None and not (self._stop or self.ended):
                now = time.monotonic()
                if now - self._last > self.stall_seconds:
                    self.error = f"{self.label} stopped sending pictures (keep its page open, with the screen on)"
                    self.ended = True
                    self._cond.notify_all()
                    return None
                if now - self._asked >= self.ask_again:
                    self._asked = now
                    self._request()
                if now >= end:
                    return None
                self._cond.wait(min(end - now, self.ask_again))
            if self._latest is None:
                return None
            (t, jpeg), self._latest = self._latest, None
            self._asked = time.monotonic()
            self._request()  # the next one travels while this one is processed
        frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            return None
        self.frames_read += 1
        return t, frame


class RealtimeSource:
    def __init__(self, uri: str, process_fps: float, live: bool = False, loop: bool = False,
                 opener: Callable[[], cv2.VideoCapture] | None = None, label: str | None = None,
                 stall_seconds: float = 10.0) -> None:  # fmt: skip
        """`opener`: opens the source (a camera by name); without it `uri` is opened as a file or address.

        `label`: how messages name the source, e.g. "camera 'OBS Virtual Camera'".
        """
        self.uri, self.live, self.loop = uri, live, loop
        self.label = label or hide_password(uri)
        self.stall_seconds = stall_seconds
        if opener is None:
            if not live and not Path(uri).exists():
                raise FileNotFoundError(f"video not found: {uri}")
            opener = self._open_uri
        self._opener = opener
        self._cap = opener()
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

    def _open_uri(self) -> cv2.VideoCapture:
        cap = cv2.VideoCapture(self.uri)
        if not cap.isOpened():
            cap.release()
            raise OSError(f"cannot open {self.label}")
        return cap

    def _reopen(self, deadline: float) -> bool:
        """A live source stopped: try to open it again until `deadline`. True if it is back."""
        self._cap.release()
        while not self._stop and time.monotonic() < deadline:
            try:
                self._cap = self._opener()
                return True
            except OSError:
                time.sleep(0.5)
        return False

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
        last_new = time.monotonic()  # live: when the picture last changed
        last_small: np.ndarray | None = None
        try:
            while not self._stop:
                if not self._cap.grab():
                    if self.live:
                        if self._reopen(last_new + self.stall_seconds):
                            continue
                        if not self._stop:
                            self.error = f"{self.label} stopped sending pictures"
                        break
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
                if ok and self.live:
                    small = frame[::16, ::16]  # enough to tell a still picture from a live one
                    if last_small is not None and small.shape == last_small.shape and np.array_equal(small, last_small):
                        if time.monotonic() - last_new > self.stall_seconds:
                            self.error = (f"{self.label} stopped sending pictures (the same picture for "
                                          f"{self.stall_seconds:.0f} s{_OBS_HINT if 'OBS' in self.label else ''})")  # fmt: skip
                            break
                    else:
                        last_new, last_small = time.monotonic(), small.copy()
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
