"""Constant-velocity Kalman filter for one bounding box.

State (8 numbers): centre x, centre y, width, height, and the velocity of each.
Measurement (4 numbers): centre x, centre y, width, height of a detection.

Width and height are tracked separately (not aspect ratio + height, as in the original ByteTrack),
because a person's box changes shape a lot when they sit down or stand up.
Noise grows with the box size, so big and small people are treated alike.
"""

from __future__ import annotations

import numpy as np
from scipy.linalg import cho_factor, cho_solve

_POS_WEIGHT = 1.0 / 20  # position noise, relative to box size
_VEL_WEIGHT = 1.0 / 160  # velocity noise, relative to box size

_F = np.eye(8)  # motion: position += velocity each step
_F[:4, 4:] = np.eye(4)
_H = np.eye(4, 8)  # we observe the position part only


def xyxy_to_cxcywh(box: np.ndarray) -> np.ndarray:
    x1, y1, x2, y2 = box
    return np.array([(x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1], dtype=float)


def cxcywh_to_xyxy(state: np.ndarray) -> np.ndarray:
    cx, cy, w, h = state[:4]
    w, h = max(w, 1.0), max(h, 1.0)
    return np.array([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], dtype=np.float32)


def _size_scale(mean: np.ndarray) -> np.ndarray:
    w, h = max(mean[2], 1.0), max(mean[3], 1.0)
    return np.array([w, h, w, h])


def initiate(measurement: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """New track from its first detection: position known, velocity unknown (zero, very uncertain)."""
    mean = np.r_[measurement, np.zeros(4)]
    s = _size_scale(mean)
    std = np.r_[2 * _POS_WEIGHT * s, 10 * _VEL_WEIGHT * s]
    return mean, np.diag(std**2)


def predict(mean: np.ndarray, cov: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Move one step forward in time."""
    s = _size_scale(mean)
    q = np.diag(np.r_[_POS_WEIGHT * s, _VEL_WEIGHT * s] ** 2)
    return _F @ mean, _F @ cov @ _F.T + q


def update(mean: np.ndarray, cov: np.ndarray, measurement: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Blend the prediction with a new detection, weighted by how uncertain each one is."""
    s = _size_scale(mean)
    r = np.diag((_POS_WEIGHT * s) ** 2)
    proj_mean = _H @ mean
    proj_cov = _H @ cov @ _H.T + r
    gain = cho_solve(cho_factor(proj_cov, lower=True), (cov @ _H.T).T).T
    mean = mean + gain @ (measurement - proj_mean)
    cov = cov - gain @ proj_cov @ gain.T
    return mean, cov
