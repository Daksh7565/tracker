"""Links short-lived track IDs to long-lived people (docs/ARCHITECTURE.md section 6).

For each new track:
1. Collect faces, at most every `check_every_seconds`, keeping the best `faces_per_track` by quality.
   After `collect_seconds`, keep looking only every `late_check_seconds` (someone who arrived with
   their back to the camera may turn round later).
2. Compare them only with people who are away: nobody else can be walking in.
   - A confident match (cosine >= threshold and clearly ahead of the runner-up) once there are
     `faces_to_decide` faces, or at the end of the collection window: same person.
   - No match at the end of the window: a new "Person N".
3. A track that ends before a decision is decided then, if it has any face.
   A track that never showed a usable face stays unidentified.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .gallery import Gallery
from .reader import FaceSample, cosine


@dataclass
class IdentityParams:
    collect_seconds: float = 10.0
    faces_per_track: int = 5
    faces_to_decide: int = 3
    check_every_seconds: float = 0.3
    late_check_seconds: float = 1.0
    match_min_cosine: float = 0.363  # OpenCV's suggested SFace threshold
    match_min_margin: float = 0.05
    gallery_max_per_person: int = 10

    @classmethod
    def from_dict(cls, d: dict) -> IdentityParams:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class _TrackFaces:
    first_seen: float
    faces: list[FaceSample] = field(default_factory=list)
    last_check: float = float("-inf")
    checks: int = 0


@dataclass
class Decision:
    track_id: int
    person_id: str
    label: str
    new: bool  # a new person was created
    score: float  # best cosine (0 for a new person with no candidates)
    t: float


class IdentityManager:
    def __init__(self, reader, gallery: Gallery, params: IdentityParams | None = None) -> None:
        self.reader = reader  # callable(frame, kpts, box) -> FaceSample | None
        self.gallery = gallery
        self.p = params or IdentityParams()
        self.owner: dict[int, str] = {}  # track -> person id, kept for the whole session
        self.active: set[int] = set()  # tracks still alive
        self.decisions: list[Decision] = []
        self._pending: dict[int, _TrackFaces] = {}

    # -- queries -----------------------------------------------------------------------------------

    def label(self, track_id: int) -> str | None:
        pid = self.owner.get(track_id)
        return self.gallery.persons[pid].label if pid else None

    def present(self) -> set[str]:
        return {self.owner[t] for t in self.active if t in self.owner}

    def away(self) -> list[str]:
        here = self.present()
        return [pid for pid in self.gallery.persons if pid not in here]

    def faces_seen(self, track_id: int) -> int:
        tf = self._pending.get(track_id)
        return len(tf.faces) if tf else 0

    # -- per frame ---------------------------------------------------------------------------------

    def observe(self, track_id: int, t: float, first_seen: float, frame, kpts, box, verified: bool) -> Decision | None:
        """A visible track this frame. `verified`: the ghost check said it is a real person."""
        self.active.add(track_id)
        if track_id in self.owner or kpts is None:
            return None
        tf = self._pending.setdefault(track_id, _TrackFaces(first_seen))
        age = t - first_seen
        if verified and tf.faces and age >= self.p.collect_seconds:  # window over: decide with what we have
            return self._decide(track_id, tf, t, final=True)
        every =self.p.check_every_seconds if age < self.p.collect_seconds else self.p.late_check_seconds
        if t - tf.last_check < every:
            return None
        tf.last_check, tf.checks = t, tf.checks + 1
        face = self.reader(frame, kpts, box)
        if face is not None:
            tf.faces.append(face)
            tf.faces.sort(key=lambda f: f.quality, reverse=True)
            del tf.faces[self.p.faces_per_track :]
        if not verified or not tf.faces:
            return None
        final = age >= self.p.collect_seconds
        return self._decide(track_id, tf, t, final=final)

    def track_removed(self, track_id: int, t: float, verified: bool) -> Decision | None:
        """The track is gone (away). Decide now if it has faces; an unverified track is just dropped."""
        self.active.discard(track_id)
        tf = self._pending.pop(track_id, None)
        if verified and tf is not None and tf.faces and track_id not in self.owner:
            return self._decide(track_id, tf, t, final=True)
        return None

    def finish(self, t: float, verified_tracks) -> list[Decision]:
        """Session end: decide every verified track that has faces but no decision yet."""
        out = []
        for tid in list(self._pending):
            tf = self._pending[tid]
            if tid in verified_tracks and tf.faces and tid not in self.owner:
                out.append(self._decide(tid, tf, t, final=True))
        return [d for d in out if d]

    # -- decisions ---------------------------------------------------------------------------------

    def _decide(self, track_id: int, tf: _TrackFaces, t: float, final: bool) -> Decision | None:
        embs = np.stack([f.embedding for f in tf.faces])
        m = self.gallery.match(embs, self.away(), self.p.match_min_cosine, self.p.match_min_margin)
        if m.person_id is not None and (final or len(tf.faces) >= self.p.faces_to_decide):
            # learn only from faces that clearly look like this person
            g = np.stack(self.gallery.persons[m.person_id].embeddings)
            good = cosine(embs, g).max(axis=1) >= self.p.match_min_cosine
            self.gallery.learn(m.person_id, [f.embedding for f, ok in zip(tf.faces, good) if ok],
                               [f.quality for f, ok in zip(tf.faces, good) if ok])  # fmt: skip
            d = Decision(track_id, m.person_id, self.gallery.persons[m.person_id].label, False, m.best, t)
        elif final:
            best = tf.faces[0]
            p = self.gallery.add_person([f.embedding for f in tf.faces], [f.quality for f in tf.faces], best.thumbnail)
            d = Decision(track_id, p.id, p.label, True, m.best, t)
        else:
            return None
        self.owner[track_id] = d.person_id
        self.decisions.append(d)
        self._pending.pop(track_id, None)
        return d
