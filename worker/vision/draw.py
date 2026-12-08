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


# Activity states (BGR), the same colours as the dashboard (frontend/src/lib/states.ts):
# working #00b894, phone #f47230, idle #257de0, away #c2c2c2. Chosen so every pair stays apart for
# colour-blind viewers; the state's name is always written next to the colour.
STATE_COLOURS = {
    "working": (148, 184, 0),
    "phone": (48, 114, 244),
    "idle": (224, 125, 37),
    "away": (194, 194, 194),
    None: (235, 235, 235),  # not settled yet
}


def draw_people(img: np.ndarray, views, min_visibility: float = 0.5) -> np.ndarray:
    """Tracks coloured by their smoothed state. Label: ID, state, and this frame's raw label if different.

    Pending tracks get a thin box, ghosts a dashed-looking grey box, lost tracks a thin grey box.
    """
    for v in views:
        x1, y1, x2, y2 = v.track.box.astype(int)
        tid = v.track.track_id
        name = f"{v.person} (ID {tid})" if getattr(v, "person", None) else f"ID {tid}"
        if v.status == "ghost":
            cv2.rectangle(img, (x1, y1), (x2, y2), (110, 110, 110), 1)
            _label(img, f"ID {tid} ghost", x1, y1, (110, 110, 110))
            continue
        if not v.visible:
            cv2.rectangle(img, (x1, y1), (x2, y2), (150, 150, 150), 1)
            _label(img, f"{name} lost ({v.state or '-'})", x1, y1, (150, 150, 150))
            continue
        colour = STATE_COLOURS.get(v.state, STATE_COLOURS[None])
        cv2.rectangle(img, (x1, y1), (x2, y2), colour, 3 if v.status == "person" else 1)
        if v.track.keypoints is not None:
            _skeleton(img, v.track.keypoints, colour, min_visibility)
        text = f"{name} {v.state or '...'}"
        if v.label and v.label != v.state:
            text += f" ({v.label}?)"
        if v.status == "pending":
            text += " [checking]"
        _label(img, text, x1, y1, colour)
    return img


def draw_preview(frame: np.ndarray, views, width: int = 640) -> np.ndarray:
    """The dashboard's live preview: a small copy of the frame with a box and label per person.

    Its longer side is at most `width` px, so a phone held upright isn't enlarged. Drawn after shrinking,
    so the labels stay readable. Ghosts are left out, and so are people out of sight for a moment
    (lost): their grey box looked like a second box on whoever stood nearby. The dashboard's
    "In view" list still shows them, as "out of sight".
    """
    s = min(1.0, width / max(frame.shape[:2]))
    size = (round(frame.shape[1] * s), round(frame.shape[0] * s))
    img = cv2.resize(frame, size, interpolation=cv2.INTER_AREA) if s < 1 else frame.copy()
    for v in views:
        if v.status == "ghost" or not v.visible:
            continue
        x1, y1, x2, y2 = (v.track.box * s).astype(int)
        colour = STATE_COLOURS.get(v.state, STATE_COLOURS[None])
        cv2.rectangle(img, (x1, y1), (x2, y2), colour, 2 if v.status == "person" else 1)
        text = f"{getattr(v, 'person', None) or f'ID {v.track.track_id}'} {v.state or '...'}"
        if v.status == "pending":
            text += " ?"
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
        ty = max(y1, th + 8)
        cv2.rectangle(img, (x1, ty - th - 8), (x1 + tw + 8, ty), colour, -1)
        cv2.putText(img, text, (x1 + 4, ty - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
    return img


def draw_object_boxes(img: np.ndarray, dets: Detections, colour=(200, 200, 200)) -> np.ndarray:
    """Thin object boxes with short names, so they don't hide the people."""
    for box, cls in zip(dets.boxes, dets.class_ids):
        x1, y1, x2, y2 = box.astype(int)
        cv2.rectangle(img, (x1, y1), (x2, y2), colour, 1)
        cv2.putText(img, COCO_NAMES[cls], (x1 + 2, y2 - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5, colour, 1, cv2.LINE_AA)
    return img


def timeline_image(
    segments, duration: float, width: int = 1200, row_h: int = 28, title: str = "", key=None
) -> np.ndarray:
    """One bar per row across the clip, coloured by state; ticks every 5 s.

    `key(segment) -> row name`; default one row per track ("ID n").
    """
    key = key or (lambda s: f"ID {s.track_id}")
    ids = sorted({key(s) for s in segments}, key=lambda k: (len(k), k))
    left, top = 150, 40
    h = top + row_h * max(len(ids), 1) + 40
    img = np.full((h, width, 3), 255, np.uint8)
    span = width - left - 20
    x_of = lambda t: int(left + span * t / max(duration, 1e-6))  # noqa: E731
    if title:
        cv2.putText(img, title, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1, cv2.LINE_AA)
    for row, tid in enumerate(ids):
        y = top + row * row_h
        cv2.putText(img, tid, (10, y + row_h - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
        for s in (s for s in segments if key(s) == tid):
            cv2.rectangle(img, (x_of(s.start), y + 4), (max(x_of(s.end), x_of(s.start) + 1), y + row_h - 4),
                          STATE_COLOURS.get(s.state, (0, 0, 0)), -1)  # fmt: skip
    y_axis = top + row_h * max(len(ids), 1) + 4
    for t in np.arange(0, duration + 1e-6, 5):
        cv2.line(img, (x_of(t), y_axis), (x_of(t), y_axis + 6), (0, 0, 0), 1)
        cv2.putText(img, f"{t:.0f}s", (x_of(t) - 10, y_axis + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1)
    x = width - 360
    for name in ("working", "phone", "idle", "away"):
        cv2.rectangle(img, (x, 12), (x + 14, 26), STATE_COLOURS[name], -1)
        cv2.putText(img, name, (x + 18, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
        x += 85
    return img
