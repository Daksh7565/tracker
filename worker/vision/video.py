"""Video sources that yield (timestamp_seconds, frame) at the processing rate."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np


class FileSource:
    """Reads a video file and yields frames at `fps`, timestamped with the video's own time.

    Using video time (frame number / native fps) makes repeated runs give identical numbers.
    Frames in between are skipped with grab() (no decoding), which keeps this fast.
    """

    def __init__(self, path: str | Path, fps: float | None = None) -> None:
        self.path = Path(path)
        self._cap = cv2.VideoCapture(str(self.path))
        if not self._cap.isOpened():
            raise FileNotFoundError(f"cannot open video {self.path}")
        self.native_fps = self._cap.get(cv2.CAP_PROP_FPS) or 25.0
        self.frame_count = int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.width = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.fps = min(fps or self.native_fps, self.native_fps)

    @property
    def duration(self) -> float:
        return self.frame_count / self.native_fps

    def __iter__(self) -> Iterator[tuple[float, np.ndarray]]:
        step = 1.0 / self.fps
        next_t, index = 0.0, 0
        self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        while self._cap.grab():
            t = index / self.native_fps
            if t + 1e-6 >= next_t:
                ok, frame = self._cap.retrieve()
                if not ok:
                    break
                yield t, frame
                next_t += step
            index += 1

    def close(self) -> None:
        self._cap.release()
