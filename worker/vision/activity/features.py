"""Per-person features for one frame, from body points and the desk objects around them.

Distances are measured in "body scales" (about one shoulder width) so the same thresholds work
for people near and far from the camera.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..models.yolo import COCO_NAMES, Detections

# COCO body-point indices
NOSE, L_EYE, R_EYE, L_EAR, R_EAR, L_SHOULDER, R_SHOULDER = 0, 1, 2, 3, 4, 5, 6
L_ELBOW, R_ELBOW, L_WRIST, R_WRIST, L_HIP, R_HIP = 7, 8, 9, 10, 11, 12
FACE_POINTS = (NOSE, L_EYE, R_EYE, L_EAR, R_EAR)
VISIBLE = 0.5  # body-point visibility needed to use a point
PHONE_ID = COCO_NAMES.index("cell phone")


@dataclass
class ActivityParams:
    reach_scales: float = 1.5  # hands this close to a work object = at the workspace
    phone_hand_scales: float = 0.5  # phone this close to a wrist = in the hand
    phone_face_scales: float = 0.8  # phone this close to the head = at the ear / face
    work_classes: tuple[str, ...] = ("laptop", "keyboard", "mouse", "tv")
    walk_speed: float = 0.25  # box moving this fast (box heights per second) = walking, not working

    @classmethod
    def from_dict(cls, d: dict) -> ActivityParams:
        kw = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        if "work_classes" in kw:
            kw["work_classes"] = tuple(kw["work_classes"])
        return cls(**kw)


@dataclass
class PersonFeatures:
    usable: bool  # enough body points to judge at all
    scale: float  # body scale in pixels
    head: np.ndarray | None = None
    face_visible: bool = False
    phone_in_hand: bool = False
    phone_near_face: bool = False
    work_class: str | None = None  # nearest work object within sight
    work_distance: float | None = None  # hands to that object, in body scales
    facing_away: bool = False
    speed: float = 0.0  # box heights per second
    walking: bool = False


def point_box_distance(p: np.ndarray, box: np.ndarray) -> float:
    """0 inside the box, else the distance to its nearest edge."""
    dx = max(box[0] - p[0], 0.0, p[0] - box[2])
    dy = max(box[1] - p[1], 0.0, p[1] - box[3])
    return float(np.hypot(dx, dy))


def body_scale(kpts: np.ndarray, box: np.ndarray) -> float:
    """About one shoulder width, from whichever body points are visible."""
    vis = kpts[:, 2] >= VISIBLE
    candidates = []
    if vis[L_SHOULDER] and vis[R_SHOULDER]:
        candidates.append(np.linalg.norm(kpts[L_SHOULDER, :2] - kpts[R_SHOULDER, :2]))
    shoulders = [kpts[i, :2] for i in (L_SHOULDER, R_SHOULDER) if vis[i]]
    hips = [kpts[i, :2] for i in (L_HIP, R_HIP) if vis[i]]
    if shoulders and hips:  # works for side views, where shoulder width collapses
        candidates.append(0.6 * np.linalg.norm(np.mean(shoulders, 0) - np.mean(hips, 0)))
    box_h = float(box[3] - box[1])
    scale = max(candidates) if candidates else 0.25 * box_h
    return float(max(scale, 0.08 * box_h, 4.0))


def _expand(box: np.ndarray, frac: float) -> np.ndarray:
    w, h = box[2] - box[0], box[3] - box[1]
    return np.array([box[0] - frac * w, box[1] - frac * h, box[2] + frac * w, box[3] + frac * h])


def compute_features(
    kpts: np.ndarray, box: np.ndarray, objects: Detections, p: ActivityParams, speed: float = 0.0
) -> PersonFeatures:
    """`speed`: how fast the person's box moves, in box heights per second (from the tracker)."""
    vis = kpts[:, 2] >= VISIBLE
    usable = int(vis[list(FACE_POINTS) + [L_SHOULDER, R_SHOULDER]].sum()) >= 2
    scale = body_scale(kpts, box)
    f = PersonFeatures(usable=usable, scale=scale, speed=speed, walking=speed >= p.walk_speed)
    if not usable:
        return f

    face = [i for i in FACE_POINTS if vis[i]]
    f.head = kpts[NOSE, :2] if vis[NOSE] else (kpts[face, :2].mean(0) if face else None)
    f.face_visible = bool(vis[NOSE] and (vis[L_EYE] or vis[R_EYE]))
    hands = [kpts[i, :2] for i in (L_WRIST, R_WRIST) if vis[i]]
    reach_points = hands or [kpts[i, :2] for i in (L_ELBOW, R_ELBOW) if vis[i]]
    reach_limit = p.reach_scales if hands else p.reach_scales + 1.0  # elbows sit further back
    if not reach_points:
        reach_points = [kpts[i, :2] for i in (L_SHOULDER, R_SHOULDER) if vis[i]]
        reach_limit = p.reach_scales + 2.0

    around = _expand(box, 0.25)
    for obj_box, cls in zip(objects.boxes, objects.class_ids):
        if cls == PHONE_ID:
            centre = (obj_box[:2] + obj_box[2:]) / 2
            if point_box_distance(centre, around) > 0:
                continue  # someone else's phone
            if hands and min(point_box_distance(h, obj_box) for h in hands) <= p.phone_hand_scales * scale:
                f.phone_in_hand = True
            if f.head is not None and point_box_distance(f.head, obj_box) <= p.phone_face_scales * scale:
                f.phone_near_face = True

    work_ids = {COCO_NAMES.index(c) for c in p.work_classes}
    best = None
    for obj_box, cls in zip(objects.boxes, objects.class_ids):
        if cls not in work_ids or not reach_points:
            continue
        d = min(point_box_distance(q, obj_box) for q in reach_points) / scale
        if d <= reach_limit and (best is None or d < best[0]):
            best = (d, COCO_NAMES[cls], obj_box)
    if best:
        f.work_distance, f.work_class = best[0], best[1]
        f.facing_away = _facing_away(kpts, vis, best[2], scale)
    return f


def _facing_away(kpts: np.ndarray, vis: np.ndarray, obj_box: np.ndarray, scale: float) -> bool:
    """Only for a clear profile view (nose + exactly one ear): is the face turned away from the object?

    Seen from behind or face-on we cannot tell, so we give the benefit of the doubt (not away).
    """
    if not vis[NOSE] or vis[L_EAR] == vis[R_EAR]:
        return False
    ear = kpts[L_EAR if vis[L_EAR] else R_EAR, :2]
    looking = np.sign(kpts[NOSE, 0] - ear[0])
    obj_dx = (obj_box[0] + obj_box[2]) / 2 - kpts[NOSE, 0]
    return bool(looking != 0 and abs(obj_dx) > scale and np.sign(obj_dx) != looking)
