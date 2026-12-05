"""Time segments per track: (track, state, start, end). Never one row per frame."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass


@dataclass
class Segment:
    track_id: int
    state: str
    start: float
    end: float | None = None

    @property
    def duration(self) -> float:
        return 0.0 if self.end is None else self.end - self.start


class Timeline:
    def __init__(self) -> None:
        self.open: dict[int, Segment] = {}
        self.closed: list[Segment] = []

    def set_state(self, track_id: int, state: str, t: float) -> Segment | None:
        """Close the track's current segment at t and open a new one. Returns the closed segment."""
        current = self.open.get(track_id)
        if current is not None and current.state == state:
            return None
        closed = None
        if current is not None:
            current.end = max(t, current.start)
            if current.end > current.start:
                self.closed.append(current)
                closed = current
        self.open[track_id] = Segment(track_id, state, t)
        return closed

    def drop_track(self, track_id: int) -> None:
        """Forget everything about a track (it turned out not to be a person)."""
        self.open.pop(track_id, None)
        self.closed = [s for s in self.closed if s.track_id != track_id]

    def close_all(self, t: float) -> list[Segment]:
        for seg in self.open.values():
            seg.end = max(t, seg.start)
            if seg.end > seg.start:
                self.closed.append(seg)
        self.open.clear()
        return sorted(self.closed, key=lambda s: (s.track_id, s.start))

    def totals(self, segments: list[Segment] | None = None) -> dict[int, dict[str, float]]:
        out: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        for s in segments if segments is not None else self.closed:
            out[s.track_id][s.state] += s.duration
        return {k: dict(v) for k, v in out.items()}


@dataclass
class PersonSegment:
    person: str | None  # None = unidentified
    track_id: int
    state: str
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def merge_by_person(segments: list[Segment], owner: dict[int, str]) -> list[PersonSegment]:
    """Track segments -> person segments.

    A person's "away" ends when they come back under a new track. Unidentified tracks keep their
    working/phone/idle time, but not "away": we can't know who left.
    """
    by_person: dict[str | None, list[Segment]] = defaultdict(list)
    for s in segments:
        by_person[owner.get(s.track_id)].append(s)
    out: list[PersonSegment] = []
    for person, segs in by_person.items():
        segs = sorted(segs, key=lambda s: (s.start, s.track_id))
        if person is None:
            out += [PersonSegment(None, s.track_id, s.state, s.start, s.end) for s in segs if s.state != "away"]
            continue
        last_end = float("-inf")
        for i, s in enumerate(segs):
            start = max(s.start, last_end)
            end = s.end
            if s.state == "away" and i + 1 < len(segs):
                end = min(end, segs[i + 1].start)  # back again
            if end > start:
                out.append(PersonSegment(person, s.track_id, s.state, start, end))
                last_end = end
    return sorted(out, key=lambda s: (s.person is None, str(s.person), s.start))
