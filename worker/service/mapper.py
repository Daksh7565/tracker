"""From the pipeline's per-track state changes and face decisions to the backend's messages.

The rules (the same as merge_by_person in step 4, done live):
- One backend segment per track segment, with a UUID made here, so re-sending is safe.
- A track with no identity yet is "Unidentified" (person_id null). It gets no away time.
- When a track is identified, all of its segments are sent again with the person filled in, and
  its time moves from Unidentified to that person. An away it had already started is opened then.
- A person who comes back under a new track: their open away segment (from the old track) ends
  where the new track began.
"""

from __future__ import annotations

import base64
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import cv2
import numpy as np

from vision.faces import Gallery
from vision.faces.gallery import Person

AWAY = "away"


@dataclass
class _Seg:
    id: str
    track_id: int
    state: str
    start: float  # video time
    end: float | None = None


class SegmentMapper:
    def __init__(self, session_id: str, t0: datetime, emit) -> None:
        """`t0`: the clock at video time 0. `emit(message)` sends one message."""
        self.session_id, self.t0, self.emit = session_id, t0, emit
        self.owner: dict[int, str] = {}  # track -> person id
        self.segs: dict[int, list[_Seg]] = {}
        self.first_seen: dict[int, float] = {}
        self._away_unidentified: dict[int, float] = {}  # removed before having an identity
        self._person_away: dict[str, _Seg] = {}  # person -> their open away segment

    def at(self, t: float) -> str:
        return (self.t0 + timedelta(seconds=t)).isoformat()

    def open_segment(self, track_id: int) -> _Seg | None:
        segs = self.segs.get(track_id)
        return segs[-1] if segs and segs[-1].end is None else None

    # -- pipeline events ---------------------------------------------------------------------------------

    def change(self, track_id: int, state: str, t: float) -> None:
        cur = self.open_segment(track_id)
        if cur is not None and cur.state == state:
            return
        start = t if cur is None else max(t, cur.start)
        if cur is not None:
            cur.end = start
            self._send(cur)
        if state == AWAY and track_id not in self.owner:
            self._away_unidentified[track_id] = start  # kept in case a face decision comes after all
            return
        seg = self._new(track_id, state, start)
        if state == AWAY:
            self._person_away[self.owner[track_id]] = seg

    def identified(self, track_id: int, person_id: str) -> None:
        self.owner[track_id] = person_id
        away = self._person_away.pop(person_id, None)
        if away is not None and away.end is None:  # back again: the old away ends where this track began
            starts = [s.start for s in self.segs.get(track_id, [])] + [self.first_seen.get(track_id, away.start)]
            away.end = max(away.start, min(starts))
            self._send(away)
        for s in self.segs.get(track_id, []):  # this track's time moves to the person
            self._send(s)
        if track_id in self._away_unidentified:
            self._person_away[person_id] = self._new(track_id, AWAY, self._away_unidentified.pop(track_id))

    def close_all(self, t: float) -> None:
        """Session end: everything open is closed at t (after that: not monitored)."""
        for segs in self.segs.values():
            if segs and segs[-1].end is None:
                segs[-1].end = max(t, segs[-1].start)
                self._send(segs[-1])
        self._away_unidentified.clear()
        self._person_away.clear()

    # -- messages ----------------------------------------------------------------------------------------

    def _new(self, track_id: int, state: str, start: float) -> _Seg:
        seg = _Seg(str(uuid.uuid4()), track_id, state, start)
        self.segs.setdefault(track_id, []).append(seg)
        self._send(seg)
        return seg

    def _send(self, s: _Seg) -> None:
        self.emit({
            "type": "segment_closed" if s.end is not None else "segment_opened",
            "id": s.id, "session_id": self.session_id, "person_id": self.owner.get(s.track_id), "state": s.state,
            "started_at": self.at(s.start), "ended_at": self.at(s.end) if s.end is not None else None,
        })  # fmt: skip


# -- the face gallery on the wire ------------------------------------------------------------------------


def encode_vector(v) -> str:
    return base64.b64encode(np.asarray(v, dtype="<f4").reshape(-1).tobytes()).decode()


def decode_vector(s: str) -> np.ndarray:
    return np.frombuffer(base64.b64decode(s), dtype="<f4").copy()


def gallery_from_backend(data: dict, max_per_person: int) -> Gallery:
    """The gallery sent with `start`. People with no fingerprints can't be matched, so they are left out."""
    g = Gallery(max_per_person)
    g.next_number = int(data.get("next_number", 1))
    for p in data.get("persons", []):
        if p.get("embeddings"):
            g.persons[p["id"]] = Person(p["id"], p["label"], [decode_vector(e["vector"]) for e in p["embeddings"]],
                                        [float(e["quality"]) for e in p["embeddings"]])  # fmt: skip
    return g


def thumbnail_jpeg(img: np.ndarray | None, size: int = 112) -> str | None:
    if img is None or img.size == 0:
        return None
    s = size / max(img.shape[:2])
    small = cv2.resize(img, (max(1, round(img.shape[1] * s)), max(1, round(img.shape[0] * s))),
                       interpolation=cv2.INTER_AREA)  # fmt: skip
    ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return base64.b64encode(buf.tobytes()).decode() if ok else None


def person_message(p: Person, new: bool, first_seen_at: str) -> dict:
    """The person with all of their current fingerprints (the backend replaces its stored set)."""
    msg = {
        "type": "person_created" if new else "person_updated",
        "id": p.id, "label": p.label, "first_seen_at": first_seen_at,
        "embeddings": [{"vector": encode_vector(e), "quality": float(q)}
                       for e, q in zip(p.embeddings, p.qualities, strict=True)],
    }  # fmt: skip
    thumb = thumbnail_jpeg(p.thumbnail) if new else None
    if thumb:
        msg["thumbnail"] = thumb
    return msg
