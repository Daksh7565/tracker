"""One processed frame, end to end: models -> filters -> tracker -> activity -> time segments.

    pose model (every frame) ─┐
                              ├─ drop people on screens ─ ByteTrack ─ verify (person / ghost)
    object model (every n-th) ┘                                         │
                                         features ─ rule ─ smoother ─ timeline

A new track is "pending" until the verifier decides. Its state changes are held back and only
written to the timeline once it is confirmed as a person. A "ghost" keeps being checked: if it
later moves or scores well, its held-back time is released; if it leaves first, it is dropped.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from .activity import (
    AWAY, ActivityParams, ObjectMemory, PersonFeatures, StateSmoother, Timeline, TrackVerifier, VerifyParams,
    compute_features, people_on_screens, raw_label,
)  # fmt: skip
from .models import Detections, YoloDetect, YoloPose
from .tracking import ByteTracker, Track, TrackerConfig


@dataclass
class PersonView:
    """What the pipeline knows about one track this frame (for drawing, logs and the backend)."""

    track: Track
    status: str  # pending | person | ghost
    state: str | None  # smoothed state, None until the first one settles
    label: str | None  # this frame's raw label
    features: PersonFeatures | None
    visible: bool  # seen this frame (False = lost, within the grace period)
    person: str | None = None  # "Person N" once the face check has decided


@dataclass
class FrameResult:
    t: float
    people: list[PersonView]
    objects: Detections
    screen_people: Detections  # dropped by the screen filter
    ran_detect: bool
    changes: list[tuple[int, str, float]] = field(default_factory=list)  # (track, new state, from time)
    identified: list = field(default_factory=list)  # face decisions made this frame
    ms: dict[str, float] = field(default_factory=dict)  # time spent per step: objects, body, faces, tracking


@dataclass
class _PersonTrack:
    smoother: StateSmoother
    held: list[tuple[str, float]] = field(default_factory=list)  # state changes while pending


class Pipeline:
    def __init__(self, cfg: dict, pose: YoloPose, detect: YoloDetect, identity=None) -> None:
        """`identity`: an IdentityManager for face re-ID, or None to skip faces."""
        self.pose, self.detect, self.identity = pose, detect, identity
        self.detect_every = int(cfg["models"]["detect"].get("every_n_frames", 1))
        self.tracker = ByteTracker(TrackerConfig.from_dict(cfg["tracker"]))
        act = cfg.get("activity", {})
        self.params = ActivityParams.from_dict(act)
        self.window = float(act.get("window_seconds", 3))
        self.dwell = float(act.get("dwell_seconds", 3))
        self.dwell_overrides = {"phone": float(act.get("phone_dwell_seconds", self.dwell))}
        filt = cfg.get("filters", {})
        self.screen_classes = tuple(filt.get("screen_classes", ("tv", "laptop")))
        self.screen_min_inside = float(filt.get("screen_min_inside", 0.8))
        self.verifier = TrackVerifier(VerifyParams.from_dict(filt.get("verify", {})))
        self.memory = ObjectMemory(set(self.params.work_classes) | set(self.screen_classes),
                                   float(act.get("object_memory_seconds", 30)))  # fmt: skip
        self.timeline = Timeline()
        self._people: dict[int, _PersonTrack] = {}
        self._objects = Detections.empty(with_keypoints=False)
        self._frames = 0
        self._last_t: float | None = None

    def _person(self, track_id: int) -> _PersonTrack:
        if track_id not in self._people:
            self._people[track_id] = _PersonTrack(StateSmoother(self.window, self.dwell, self.dwell_overrides))
        return self._people[track_id]

    def _record(self, tid: int, status: str, state: str, t: float, changes: list) -> None:
        if status == "person":
            self.timeline.set_state(tid, state, t)
            changes.append((tid, state, t))
        else:  # pending or ghost: hold back until it is confirmed as a person
            self._person(tid).held.append((state, t))

    def process(self, t: float, frame: np.ndarray) -> FrameResult:
        dt = t - self._last_t if self._last_t is not None and t > self._last_t else 0.1
        self._last_t = t
        ran_detect = self._frames % self.detect_every == 0
        self._frames += 1
        c0 = time.perf_counter()
        if ran_detect:
            fresh = self.detect(frame)
            self.memory.update(fresh, t)
            self._objects = self.memory.merged_with(fresh)  # this frame's phones + remembered desk objects
        c1 = time.perf_counter()
        people = self.pose(frame)
        c2 = time.perf_counter()
        faces_s = 0.0
        on_screen = people_on_screens(people, self._objects, self.screen_classes, self.screen_min_inside)
        kept, screen_people = people.select(~on_screen), people.select(on_screen)
        result = self.tracker.update(kept, t)

        views, changes, identified = [], [], []
        for tr, visible in [(tr, True) for tr in result.tracks] + [(tr, False) for tr in result.lost]:
            tid = tr.track_id
            p = self._person(tid)
            feats, label = None, None
            if visible and tr.keypoints is not None:
                speed = float(np.hypot(tr.mean[4], tr.mean[5])) / dt / max(float(tr.mean[3]), 1.0)
                feats = compute_features(tr.keypoints, tr.det_box if tr.det_box is not None else tr.box,
                                         self._objects, self.params, speed)  # fmt: skip
                label = raw_label(feats, self.params)
            prev = self.verifier.status.get(tid, "pending")
            if visible:
                status = self.verifier.update(tid, t, tr.first_seen, tr.score,
                                              tr.det_box if tr.det_box is not None else tr.box)  # fmt: skip
            else:
                status = prev
            if prev != "person" and status == "person":  # release what was held back
                for state, since in p.held:
                    self.timeline.set_state(tid, state, since)
                    changes.append((tid, state, since))
                p.held.clear()
            switched = p.smoother.update(t, label, first_seen=tr.first_seen)
            if switched is not None:
                self._record(tid, status, p.smoother.state, switched, changes)
            if self.identity is not None and visible and status != "ghost":
                box = tr.det_box if tr.det_box is not None else tr.box
                f0 = time.perf_counter()
                d = self.identity.observe(tid, t, tr.first_seen, frame, tr.keypoints, box, status == "person")
                faces_s += time.perf_counter() - f0
                if d is not None:
                    identified.append(d)
            person = self.identity.label(tid) if self.identity is not None else None
            views.append(PersonView(tr, status, p.smoother.state, label, feats, visible, person))

        for tr in result.removed:  # unseen beyond the grace period: away from the last sighting
            tid = tr.track_id
            if self.verifier.status.get(tid) == "person":
                self.timeline.set_state(tid, AWAY, tr.last_seen)
                changes.append((tid, AWAY, tr.last_seen))
            self._people.pop(tid, None)
            if self.identity is not None:
                d = self.identity.track_removed(tid, t, self.verifier.status.get(tid) == "person")
                if d is not None:
                    identified.append(d)
            self.verifier.forget(tid)

        c3 = time.perf_counter()
        ms = {"objects": 1000 * (c1 - c0), "body": 1000 * (c2 - c1), "faces": 1000 * faces_s,
              "tracking": 1000 * (c3 - c2 - faces_s)}  # fmt: skip
        return FrameResult(t, views, self._objects, screen_people, ran_detect, changes, identified, ms)

    def finish(self, t: float):
        """End of video / camera off: close every open segment at t (after that: not monitored)."""
        if self.identity is not None:
            verified = {tid for tid, s in self.verifier.status.items() if s == "person"}
            self.identity.finish(t, verified)
        return self.timeline.close_all(t)
