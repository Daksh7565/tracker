"""Drawing helpers for annotated frames (checks, offline runs, dashboard preview)."""

from __future__ import annotations

import cv2
import numpy as np

from .models.yolo import COCO_NAMES, Detections

# COCO body-point pairs that form the skeleton (0-based indices).
SKELETON = (
    (15, 13), (13, 11), (16, 14), (14, 12), (11, 12), (5, 11), (6, 12), (5, 6), (5, 7),
    (6, 8), (7, 9), (8, 10), (1, 2), (0, 1), (0, 2), (1, 3), (2, 4), (3, 5), (4, 6),
)  # fmt: skip

PERSON_COLOUR = (80, 200, 80)
OBJECT_COLOUR = (40, 160, 255)
POINT_COLOUR = (255, 80, 200)


def _label(img: np.ndarray, text: str, x: int, y: int, colour: tuple[int, int, int]) -> None:
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 1)
    y = max(y, th + 6)
    cv2.rectangle(img, (x, y - th - 6), (x + tw + 6, y), colour, -1)
    cv2.putText(img, text, (x + 3, y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1, cv2.LINE_AA)


def draw_pose(img: np.ndarray, dets: Detections, min_visibility: float = 0.5) -> np.ndarray:
    for box, score, kpts in zip(dets.boxes, dets.scores, dets.keypoints):
        x1, y1, x2, y2 = box.astype(int)
        cv2.rectangle(img, (x1, y1), (x2, y2), PERSON_COLOUR, 2)
        _label(img, f"person {score:.2f}", x1, y1, PERSON_COLOUR)
        visible = kpts[:, 2] >= min_visibility
        for a, b in SKELETON:
            if visible[a] and visible[b]:
                pa, pb = kpts[a, :2].astype(int), kpts[b, :2].astype(int)
                cv2.line(img, tuple(pa), tuple(pb), POINT_COLOUR, 2, cv2.LINE_AA)
        for (x, y, _), v in zip(kpts, visible):
            if v:
                cv2.circle(img, (int(x), int(y)), 4, POINT_COLOUR, -1, cv2.LINE_AA)
    return img


_ID_COLOURS = (
    (80, 200, 80), (255, 160, 40), (60, 140, 255), (220, 80, 220), (40, 220, 220),
    (160, 120, 255), (90, 180, 140), (240, 220, 60), (120, 90, 200), (200, 140, 100),
)  # fmt: skip


def id_colour(track_id: int) -> tuple[int, int, int]:
    return _ID_COLOURS[(track_id - 1) % len(_ID_COLOURS)]


def _skeleton(img: np.ndarray, kpts: np.ndarray, colour: tuple[int, int, int], min_visibility: float) -> None:
    visible = kpts[:, 2] >= min_visibility
    for a, b in SKELETON:
        if visible[a] and visible[b]:
            cv2.line(img, tuple(kpts[a, :2].astype(int)), tuple(kpts[b, :2].astype(int)), colour, 2, cv2.LINE_AA)
    for (x, y, _), v in zip(kpts, visible):
        if v:
            cv2.circle(img, (int(x), int(y)), 4, colour, -1, cv2.LINE_AA)


def draw_tracks(img: np.ndarray, tracks, lost=(), min_visibility: float = 0.5) -> np.ndarray:
    """Confirmed tracks in their ID colour; lost tracks as a thin grey box where they wait."""
    for tr in lost:
        x1, y1, x2, y2 = tr.box.astype(int)
        cv2.rectangle(img, (x1, y1), (x2, y2), (150, 150, 150), 1)
        _label(img, f"ID {tr.track_id} lost", x1, y1, (150, 150, 150))
    for tr in tracks:
        colour = id_colour(tr.track_id)
        x1, y1, x2, y2 = tr.box.astype(int)
        cv2.rectangle(img, (x1, y1), (x2, y2), colour, 3)
        if tr.keypoints is not None:
            _skeleton(img, tr.keypoints, colour, min_visibility)
        _label(img, f"ID {tr.track_id}", x1, y1, colour)
    return img


def draw_objects(img: np.ndarray, dets: Detections) -> np.ndarray:
    for box, score, cls in zip(dets.boxes, dets.scores, dets.class_ids):
        x1, y1, x2, y2 = box.astype(int)
        cv2.rectangle(img, (x1, y1), (x2, y2), OBJECT_COLOUR, 2)
        _label(img, f"{COCO_NAMES[cls]} {score:.2f}", x1, y1, OBJECT_COLOUR)
    return img
