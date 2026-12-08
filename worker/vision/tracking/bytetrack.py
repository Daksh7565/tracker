"""ByteTrack: keeps the same ID on each person from frame to frame.

Each frame (docs/ARCHITECTURE.md section 6):
0. Double boxes on one person are dropped, keeping the most confident (dedupe.py).
1. The Kalman filter predicts where every track is now.
2. Hungarian matching pairs tracks with HIGH-confidence boxes by overlap (IoU).
3. Tracks still unmatched get a second chance against LOW-confidence boxes (half-hidden people).
   Confirmed tracks that found no box become LOST.
4. A leftover high box whose body points sit where a track's were, lost less than `revive_seconds`
   ago, takes that track back. This happens when the model switches one person's box between the
   whole body and the upper body: the two boxes overlap too little for step 2, but the head,
   shoulders and arms haven't moved (scripts/measure_duplicates.py, Open.md task 3).
5. Tentative tracks (seen once) try to match the leftover high boxes; confirmed after `confirm_hits`.
6. Leftover high boxes start new tentative tracks.
7. Tracks lost for longer than `grace_seconds` are removed: that person is now away.

Office-specific choice: a lost track's velocity is set to zero, so its box waits where the
person was last seen (people get hidden at their desk; they don't keep gliding).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import numpy as np
from scipy.optimize import linear_sum_assignment

from ..models.yolo import Detections
from . import kalman
from .dedupe import drop_same_person, point_distance, same_person


class TrackState(Enum):
    TENTATIVE = "tentative"  # seen, not yet confirmed; has no public ID
    TRACKED = "tracked"  # confirmed and seen in the latest frame
    LOST = "lost"  # confirmed, not seen recently, still within the grace period


@dataclass
class TrackerConfig:
    high_confidence: float = 0.5
    low_confidence: float = 0.1
    new_track_confidence: float = 0.5
    min_match_iou: float = 0.2  # first pass
    low_match_iou: float = 0.5  # second pass: low-confidence boxes must overlap more
    tentative_match_iou: float = 0.3
    confirm_hits: int = 2
    grace_seconds: float = 5.0
    same_person_distance: float = 0.0  # step 0: body points closer than this x box height = one person; 0 = off
    revive_distance: float = 0.0  # step 4: the same test between a new box and a lost track; 0 = off
    revive_seconds: float = 1.0  # step 4: only for tracks lost at most this long ago

    @classmethod
    def from_dict(cls, d: dict) -> TrackerConfig:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass(eq=False)
class Track:
    mean: np.ndarray
    cov: np.ndarray
    score: float
    first_seen: float
    last_seen: float
    keypoints: np.ndarray | None = None  # latest matched body points (17, 3)
    det_box: np.ndarray | None = None  # latest matched raw detection box
    track_id: int = -1  # -1 until confirmed
    state: TrackState = TrackState.TENTATIVE
    hits: int = 1
    refound: int = 0  # times it came back from LOST
    updated_this_frame: bool = field(default=True, repr=False)

    @property
    def box(self) -> np.ndarray:
        """Smoothed box (x1, y1, x2, y2) from the Kalman state."""
        return kalman.cxcywh_to_xyxy(self.mean)

    def predict(self) -> None:
        self.mean, self.cov = kalman.predict(self.mean, self.cov)
        self.updated_this_frame = False

    def update(self, dets: Detections, i: int, t: float) -> None:
        self.mean, self.cov = kalman.update(self.mean, self.cov, kalman.xyxy_to_cxcywh(dets.boxes[i]))
        self.score = float(dets.scores[i])
        self.det_box = dets.boxes[i].copy()
        if dets.keypoints is not None:
            self.keypoints = dets.keypoints[i].copy()
        self.last_seen = t
        self.hits += 1
        self.updated_this_frame = True


@dataclass
class TrackerResult:
    tracks: list[Track]  # confirmed and seen this frame
    lost: list[Track]  # confirmed, unseen, still within the grace period
    new: list[Track]  # confirmed this frame (subset of tracks)
    refound: list[Track]  # came back from LOST this frame (subset of tracks)
    removed: list[Track]  # unseen longer than the grace period: dropped this frame
    revived: list[Track] = field(default_factory=list)  # kept their ID by body points (step 4; subset of tracks)


def iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)))
    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = (x2 - x1).clip(0) * (y2 - y1).clip(0)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    return inter / (area_a[:, None] + area_b[None, :] - inter + 1e-9)


def associate_points(
    tracks: list[Track], dets: Detections, idx: np.ndarray, max_distance: float
) -> tuple[list[tuple[int, int]], list[int]]:
    """Hungarian matching on body-point distance (dedupe.point_distance) between each track's last
    body points and the boxes dets[idx]. Returns (matches, unmatched positions in idx)."""
    if not tracks or len(idx) == 0 or dets.keypoints is None:
        return [], list(range(len(idx)))
    cost = np.full((len(tracks), len(idx)), np.inf)
    for r, tr in enumerate(tracks):
        for c, i in enumerate(idx):
            if (tr.keypoints is not None and tr.det_box is not None
                    and same_person(tr.keypoints, dets.keypoints[i], tr.det_box, dets.boxes[i], max_distance)):
                cost[r, c] = point_distance(tr.keypoints, dets.keypoints[i], tr.det_box, dets.boxes[i])[1]
    ok = np.isfinite(cost)
    rows, cols = linear_sum_assignment(np.where(ok, cost, 1e6))
    matches = [(r, c) for r, c in zip(rows, cols) if ok[r, c]]
    matched_c = {c for _, c in matches}
    return matches, [j for j in range(len(idx)) if j not in matched_c]


def associate(
    tracks: list[Track], boxes: np.ndarray, min_iou: float
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """Hungarian matching on 1 - IoU. Returns (matches, unmatched track idx, unmatched box idx)."""
    if not tracks or len(boxes) == 0:
        return [], list(range(len(tracks))), list(range(len(boxes)))
    cost = 1.0 - iou_matrix(np.stack([t.box for t in tracks]), boxes)
    max_cost = 1.0 - min_iou
    rows, cols = linear_sum_assignment(np.where(cost > max_cost, 1e6, cost))
    matches = [(r, c) for r, c in zip(rows, cols) if cost[r, c] <= max_cost]
    matched_r = {r for r, _ in matches}
    matched_c = {c for _, c in matches}
    return (
        matches,
        [i for i in range(len(tracks)) if i not in matched_r],
        [j for j in range(len(boxes)) if j not in matched_c],
    )


class ByteTracker:
    def __init__(self, config: TrackerConfig | None = None) -> None:
        self.cfg = config or TrackerConfig()
        self.tracks: list[Track] = []
        self._next_id = 1
        self._frames = 0

    def _confirm(self, track: Track) -> None:
        track.state = TrackState.TRACKED
        track.track_id = self._next_id
        self._next_id += 1

    def predict_only(self) -> list[Track]:
        """Advance one step without detections (a frame where the model was skipped)."""
        for tr in self.tracks:
            tr.predict()
        return [tr for tr in self.tracks if tr.state == TrackState.TRACKED]

    def update(self, dets: Detections, t: float) -> TrackerResult:
        """One processed frame: detections (frame pixels) at time t (seconds)."""
        cfg = self.cfg
        self._frames += 1
        dets = drop_same_person(dets, cfg.same_person_distance)
        for tr in self.tracks:
            tr.predict()

        high_idx = np.flatnonzero(dets.scores >= cfg.high_confidence)
        low_idx = np.flatnonzero((dets.scores >= cfg.low_confidence) & (dets.scores < cfg.high_confidence))
        confirmed = [tr for tr in self.tracks if tr.state in (TrackState.TRACKED, TrackState.LOST)]
        tentative = [tr for tr in self.tracks if tr.state == TrackState.TENTATIVE]
        was_lost = {id(tr) for tr in confirmed if tr.state == TrackState.LOST}

        # Pass 1: confirmed tracks (tracked + lost) vs high-confidence boxes.
        m1, u_conf, u_high = associate(confirmed, dets.boxes[high_idx], cfg.min_match_iou)
        for ti, di in m1:
            confirmed[ti].update(dets, int(high_idx[di]), t)
            confirmed[ti].state = TrackState.TRACKED

        # Pass 2: tracks that were tracked last frame vs low-confidence boxes.
        second = [confirmed[i] for i in u_conf if id(confirmed[i]) not in was_lost]
        m2, u_second, _ = associate(second, dets.boxes[low_idx], cfg.low_match_iou)
        for ti, di in m2:
            second[ti].update(dets, int(low_idx[di]), t)
        for ti in u_second:
            tr = second[ti]
            tr.state = TrackState.LOST
            tr.mean[4:] = 0.0  # wait where last seen

        revived: list[Track] = []
        # Pass 3: recently lost tracks (including those lost just now) vs leftover high boxes, by body points.
        left_high = high_idx[u_high]
        if cfg.revive_distance > 0:
            lost = [tr for tr in confirmed
                    if tr.state == TrackState.LOST and t - tr.last_seen <= cfg.revive_seconds]  # fmt: skip
            m_pts, u_pts = associate_points(lost, dets, left_high, cfg.revive_distance)
            for ti, di in m_pts:
                lost[ti].update(dets, int(left_high[di]), t)
                lost[ti].state = TrackState.TRACKED
                revived.append(lost[ti])
            left_high = left_high[u_pts]

        # Pass 4: tentative tracks vs leftover high boxes.
        m3, u_tent, u_left = associate(tentative, dets.boxes[left_high], cfg.tentative_match_iou)
        new: list[Track] = []
        for ti, di in m3:
            tr = tentative[ti]
            tr.update(dets, int(left_high[di]), t)
            if tr.hits >= cfg.confirm_hits:
                self._confirm(tr)
                new.append(tr)
        dead_tentative = {id(tentative[i]) for i in u_tent}

        # New tracks from leftover high boxes.
        for di in u_left:
            i = int(left_high[di])
            if dets.scores[i] < cfg.new_track_confidence:
                continue
            mean, cov = kalman.initiate(kalman.xyxy_to_cxcywh(dets.boxes[i]))
            tr = Track(mean, cov, float(dets.scores[i]), t, t, det_box=dets.boxes[i].copy())
            if dets.keypoints is not None:
                tr.keypoints = dets.keypoints[i].copy()
            if self._frames == 1 or cfg.confirm_hits <= 1:  # everyone in the very first frame is real
                self._confirm(tr)
                new.append(tr)
            self.tracks.append(tr)

        # Remove unconfirmed one-frame blips and tracks lost beyond the grace period.
        removed = [
            tr for tr in self.tracks
            if tr.state == TrackState.LOST and t - tr.last_seen > cfg.grace_seconds
        ]  # fmt: skip
        gone = dead_tentative | {id(tr) for tr in removed}
        self.tracks = [tr for tr in self.tracks if id(tr) not in gone]

        refound = []
        for tr in self.tracks:
            if tr.state == TrackState.TRACKED and id(tr) in was_lost:
                tr.refound += 1
                refound.append(tr)

        return TrackerResult(
            tracks=[tr for tr in self.tracks if tr.state == TrackState.TRACKED],
            lost=[tr for tr in self.tracks if tr.state == TrackState.LOST],
            new=new,
            refound=refound,
            removed=removed,
            revived=revived,
        )
