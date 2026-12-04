"""Remembers desk objects between detections.

Laptops, keyboards and monitors barely move, but the object model misses them in many frames:
the person hides them, the image is blurred, or the angle is odd. Each object is kept for
`memory_seconds` after it was last seen, so one good detection covers the gaps.
Phones are never remembered: a phone state needs a phone in this frame.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..models.yolo import COCO_NAMES, Detections
from ..tracking.bytetrack import iou_matrix


@dataclass
class _Remembered:
    box: np.ndarray
    class_id: int
    score: float
    last_seen: float
    hits: int = 1


class ObjectMemory:
    def __init__(self, classes, memory_seconds: float = 30.0, match_iou: float = 0.3, min_hits: int = 2):
        self.class_ids = {COCO_NAMES.index(c) for c in classes}
        self.memory = memory_seconds
        self.match_iou = match_iou
        self.min_hits = min_hits  # a one-off false detection is not remembered
        self.items: list[_Remembered] = []

    def update(self, objects: Detections, t: float) -> None:
        for box, score, cls in zip(objects.boxes, objects.scores, objects.class_ids):
            if int(cls) not in self.class_ids:
                continue
            same = [m for m in self.items if m.class_id == cls]
            ious = iou_matrix(box[None], np.stack([m.box for m in same]))[0] if same else np.zeros(0)
            if len(ious) and ious.max() >= self.match_iou:
                m = same[int(ious.argmax())]
                m.box, m.score, m.last_seen, m.hits = box.copy(), float(score), t, m.hits + 1
            else:
                self.items.append(_Remembered(box.copy(), int(cls), float(score), t))
        self.items = [m for m in self.items if t - m.last_seen <= self.memory]

    def current(self) -> Detections:
        ready = [m for m in self.items if m.hits >= self.min_hits]
        if not ready:
            return Detections.empty()
        return Detections(
            np.stack([m.box for m in ready]).astype(np.float32),
            np.array([m.score for m in ready], np.float32),
            np.array([m.class_id for m in ready], np.int64),
        )

    def merged_with(self, objects: Detections) -> Detections:
        """This frame's other objects (phones) plus the remembered work objects."""
        others = objects.select(~np.isin(objects.class_ids, list(self.class_ids)))
        mem = self.current()
        return Detections(
            np.concatenate([others.boxes, mem.boxes]), np.concatenate([others.scores, mem.scores]),
            np.concatenate([others.class_ids, mem.class_ids]),
        )  # fmt: skip
