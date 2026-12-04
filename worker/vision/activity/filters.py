"""Filters for false "people" found in step 2 (docs/results/step2-tracking.md).

1. People on screens: a person box lying mostly inside a monitor or laptop box is an image, not a person.
2. Ghosts: a track whose detection scores stay low AND whose body points never move is an object
   (e.g. a jacket on a chair). New tracks start "pending" and become "person" or "ghost".
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from ..models.yolo import COCO_NAMES, Detections


def people_on_screens(
    people: Detections, objects: Detections, screen_classes=("tv", "laptop"), min_inside: float = 0.8
) -> np.ndarray:
    """Boolean mask over people: True where the person box lies mostly inside a screen box."""
    screen_ids = [COCO_NAMES.index(c) for c in screen_classes]
    screens = objects.boxes[np.isin(objects.class_ids, screen_ids)]
    if len(people) == 0 or len(screens) == 0:
        return np.zeros(len(people), dtype=bool)
    p, s = people.boxes, screens
    iw = (np.minimum(p[:, None, 2], s[None, :, 2]) - np.maximum(p[:, None, 0], s[None, :, 0])).clip(0)
    ih = (np.minimum(p[:, None, 3], s[None, :, 3]) - np.maximum(p[:, None, 1], s[None, :, 1])).clip(0)
    area = ((p[:, 2] - p[:, 0]) * (p[:, 3] - p[:, 1]))[:, None]
    return ((iw * ih) / np.maximum(area, 1e-9)).max(1) >= min_inside


@dataclass
class VerifyParams:
    min_seconds: float = 1.0  # look at a new track at least this long
    max_seconds: float = 8.0  # still undecided after this long = ghost (can still turn into a person)
    min_median_score: float = 0.5  # confident detections over the recent window = a person
    min_motion: float = 1.0  # or the box has moved this far from where it started (box heights) = a person
    window_seconds: float = 4.0  # recent window for the score
    anchor_seconds: float = 1.0  # "where it started" = median box over the track's first second
    min_samples: int = 5  # boxes needed for "where it started" and for "where it is now"

    @classmethod
    def from_dict(cls, d: dict) -> VerifyParams:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


def _box_summary(boxes: list[np.ndarray]) -> np.ndarray:
    """Median centre x, centre y and height: jitter from frame to frame cancels out."""
    b = np.stack(boxes)
    return np.median(np.stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2, b[:, 3] - b[:, 1]], 1), 0)


class TrackVerifier:
    """Is a new track a real person, or an object shaped like one (a jacket on a chair)?

    Body points are no use here: on a low-confidence detection they jump around frame to frame.
    The box is steadier, and median positions cancel the jitter.
    """

    def __init__(self, params: VerifyParams | None = None) -> None:
        self.p = params or VerifyParams()
        self.status: dict[int, str] = {}
        self._recent: dict[int, deque] = {}  # (t, score, box) over the window
        self._first: dict[int, list] = {}  # boxes from the track's first second
        self._anchor: dict[int, np.ndarray] = {}
        self.last_motion: dict[int, float] = {}

    def update(self, track_id: int, t: float, first_seen: float, score: float, box: np.ndarray) -> str:
        status = self.status.get(track_id, "pending")
        if status == "person":
            return status
        recent = self._recent.setdefault(track_id, deque())
        recent.append((t, score, box))
        while recent and recent[0][0] < t - self.p.window_seconds:
            recent.popleft()
        age = t - first_seen
        if track_id not in self._anchor:
            first = self._first.setdefault(track_id, [])
            first.append(box)
            if age >= self.p.anchor_seconds and len(first) >= self.p.min_samples:
                self._anchor[track_id] = _box_summary(self._first.pop(track_id))
        motion = 0.0
        last = [b for (tt, _, b) in recent if tt >= t - self.p.anchor_seconds]
        if track_id in self._anchor and len(last) >= self.p.min_samples:  # a few frames are not enough
            now, start = _box_summary(last), self._anchor[track_id]
            height = max(start[2], 1.0)
            motion = max(np.hypot(*(now[:2] - start[:2])), abs(now[2] - start[2])) / height
        self.last_motion[track_id] = motion
        median_score = float(np.median([s for _, s, _ in recent]))
        if age >= self.p.min_seconds and (median_score >= self.p.min_median_score or motion >= self.p.min_motion):
            status = "person"
        elif age >= self.p.max_seconds:
            status = "ghost"
        self.status[track_id] = status
        if status == "person":  # final: free the samples
            self._recent.pop(track_id, None)
            self._first.pop(track_id, None)
        return status

    def forget(self, track_id: int) -> None:
        for d in (self.status, self._recent, self._first, self._anchor, self.last_motion):
            d.pop(track_id, None)
