"""Remove double boxes on one person before tracking.

The body model sometimes gives one person two boxes, for example one around the whole body and one
around the upper body. They overlap too little for the model's own duplicate check (nms_iou 0.7),
so each gets its own ID. Box overlap alone can't tell them apart from two real people: someone at
the back of the room can sit entirely inside the box of someone near the camera.

Body points can. Both boxes of one person put the same head, shoulders and arms in the same place,
while two people never share them. So two boxes are the same person when they overlap and their
shared body points coincide; the less confident box is dropped.
"""

from __future__ import annotations

import numpy as np

from ..models.yolo import Detections

VISIBLE = 0.5  # a body point counts when the model is at least this sure of it
MIN_SHARED = 3  # body points both boxes must see
MIN_INSIDE = 0.3  # share of the smaller box inside the other


def point_distance(ka: np.ndarray, kb: np.ndarray, box_a: np.ndarray, box_b: np.ndarray) -> tuple[int, float]:
    """(body points both see, their median distance as a share of the smaller box's height)."""
    shared = (ka[:, 2] >= VISIBLE) & (kb[:, 2] >= VISIBLE)
    n = int(shared.sum())
    if n == 0:
        return 0, float("inf")
    d = np.hypot(ka[shared, 0] - kb[shared, 0], ka[shared, 1] - kb[shared, 1])
    h = min(box_a[3] - box_a[1], box_b[3] - box_b[1])
    return n, float(np.median(d) / max(float(h), 1.0))


def _inside(a: np.ndarray, b: np.ndarray) -> float:
    iw = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    ih = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return float(iw * ih / max(smaller, 1e-9))


def same_person(ka: np.ndarray, kb: np.ndarray, box_a: np.ndarray, box_b: np.ndarray, max_distance: float) -> bool:
    if _inside(box_a, box_b) < MIN_INSIDE:
        return False
    n, dist = point_distance(ka, kb, box_a, box_b)
    return n >= MIN_SHARED and dist < max_distance


def drop_same_person(dets: Detections, max_distance: float) -> Detections:
    """Keep the most confident box of each person. `max_distance` 0 turns it off."""
    if max_distance <= 0 or dets.keypoints is None or len(dets) < 2:
        return dets
    order = np.argsort(-dets.scores)
    keep: list[int] = []
    for i in order:
        if not any(same_person(dets.keypoints[i], dets.keypoints[k], dets.boxes[i], dets.boxes[k], max_distance)
                   for k in keep):  # fmt: skip
            keep.append(int(i))
    if len(keep) == len(dets):
        return dets
    mask = np.zeros(len(dets), bool)
    mask[keep] = True
    return dets.select(mask)
