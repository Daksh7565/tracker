"""One face from one tracked person: head crop -> YuNet -> align -> quality -> SFace fingerprint.

The head is cut out using the face body points from the pose model, so YuNet only ever looks at a
small image, and a small far-away head can be enlarged first.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from ..activity.features import FACE_POINTS, L_EYE, L_SHOULDER, NOSE, R_EYE, R_SHOULDER, VISIBLE


@dataclass
class FaceParams:
    min_face_px: float = 24.0  # face narrower than this (in frame pixels) is too small to trust
    min_quality: float = 0.10
    full_size_px: float = 60.0  # a face this wide gets full marks for size
    detect_score: float = 0.7  # YuNet confidence

    @classmethod
    def from_dict(cls, d: dict) -> FaceParams:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class FaceSample:
    embedding: np.ndarray  # (128,) float32, unit length
    quality: float  # 0..1: detection score x size x sharpness x how front-facing
    width_px: float  # face width in frame pixels
    thumbnail: np.ndarray  # aligned 112x112 BGR face


def head_box(kpts: np.ndarray, box: np.ndarray) -> np.ndarray | None:
    """Square around the head, or None when the face is not towards the camera (no nose and eye)."""
    vis = kpts[:, 2] >= VISIBLE
    if not (vis[NOSE] and (vis[L_EYE] or vis[R_EYE])):
        return None
    pts = kpts[[i for i in FACE_POINTS if vis[i]], :2]
    cx, cy = pts.mean(0)
    size = 2.5 * float(np.ptp(pts, axis=0).max())
    if vis[L_SHOULDER] and vis[R_SHOULDER]:
        size = max(size, 1.1 * float(np.linalg.norm(kpts[L_SHOULDER, :2] - kpts[R_SHOULDER, :2])))
    size = max(size, 0.12 * float(box[3] - box[1]), 24.0)
    return np.array([cx - size / 2, cy - 0.55 * size, cx + size / 2, cy + 0.45 * size])


def cosine(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Cosine similarity of unit vectors: a (n, d) x b (m, d) -> (n, m)."""
    return np.atleast_2d(a) @ np.atleast_2d(b).T


class FaceReader:
    def __init__(self, yunet_path: str | Path, sface_path: str | Path, params: FaceParams | None = None):
        self.p = params or FaceParams()
        self.detector = cv2.FaceDetectorYN.create(str(yunet_path), "", (160, 160), self.p.detect_score, 0.3, 20)
        self.recognizer = cv2.FaceRecognizerSF.create(str(sface_path), "")

    def __call__(self, frame: np.ndarray, kpts: np.ndarray, box: np.ndarray) -> FaceSample | None:
        hb = head_box(kpts, box)
        if hb is None:
            return None
        h, w = frame.shape[:2]
        x1, y1 = int(max(hb[0], 0)), int(max(hb[1], 0))
        x2, y2 = int(min(hb[2], w)), int(min(hb[3], h))
        if x2 - x1 < 16 or y2 - y1 < 16:
            return None
        crop = frame[y1:y2, x1:x2]
        side = max(crop.shape[:2])
        s = min(max(1.0, 160.0 / side), 320.0 / side)  # enlarge small heads, shrink big ones
        if s != 1.0:
            crop = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
        self.detector.setInputSize((crop.shape[1], crop.shape[0]))
        _, faces = self.detector.detect(crop)
        if faces is None or len(faces) == 0:
            return None
        nose = (kpts[NOSE, :2] - (x1, y1)) * s
        centres = faces[:, :2] + faces[:, 2:4] / 2
        face = faces[int(np.argmin(np.linalg.norm(centres - nose, axis=1)))]
        fx, fy, fw, fh = face[:4]
        if not (fx - 0.2 * fw <= nose[0] <= fx + 1.2 * fw and fy - 0.2 * fh <= nose[1] <= fy + 1.2 * fh):
            return None  # the face found belongs to someone else in the crop
        width_px = float(fw / s)
        if width_px < self.p.min_face_px:
            return None
        aligned = self.recognizer.alignCrop(crop, face)
        quality = self._quality(face, aligned, width_px)
        if quality < self.p.min_quality:
            return None
        emb = self.recognizer.feature(aligned).reshape(-1).astype(np.float32)
        return FaceSample(emb / max(float(np.linalg.norm(emb)), 1e-9), quality, width_px, aligned)

    def _quality(self, face: np.ndarray, aligned: np.ndarray, width_px: float) -> float:
        right_eye, left_eye, nose = face[4:6], face[6:8], face[8:10]
        eye_dist = max(float(np.linalg.norm(left_eye - right_eye)), 1.0)
        yaw = abs(float(nose[0] - (left_eye[0] + right_eye[0]) / 2)) / eye_dist  # 0 = facing the camera
        frontal = float(np.clip(1.0 - yaw / 0.6, 0.0, 1.0))
        size = float(np.clip(width_px / self.p.full_size_px, 0.0, 1.0))
        sharp = float(np.clip(cv2.Laplacian(cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var() / 200, 0, 1))
        return float(face[14]) * size * frontal * np.sqrt(sharp)
