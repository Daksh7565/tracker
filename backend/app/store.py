"""Database work for sessions and worker messages. Plain sync functions; the hub runs them in a thread.

Saving is idempotent: persons and segments are keyed by the worker's own IDs, so a message sent
twice (after a reconnect) changes nothing the second time.
"""

from __future__ import annotations

import base64
import binascii
import re
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .models import (
    EMBEDDING_BYTES,
    ActivitySegment,
    Camera,
    FaceEmbedding,
    Person,
    TrackingSession,
)
from .schemas import PersonMsg, SegmentMsg, SessionOut

MAX_FACES_PER_PERSON = 20


class Rejected(Exception):
    """A message that can never be saved. The worker is told (nack) and should drop it."""


@dataclass
class ActiveSession:
    """The running session, cached in memory so live messages need no database round trip."""

    id: uuid.UUID
    camera_id: uuid.UUID
    status: str
    started_at: datetime
    last_heartbeat_at: datetime | None
    worker_id: str | None = None
    worker_device: str | None = None


def session_out(s: TrackingSession) -> SessionOut:
    return SessionOut(id=s.id, camera_id=s.camera_id, camera_name=s.camera.name, status=s.status,
                      started_at=s.started_at, ended_at=s.ended_at, end_reason=s.end_reason,
                      last_heartbeat_at=s.last_heartbeat_at, error=s.error, worker_id=s.worker_id,
                      worker_device=s.worker_device)  # fmt: skip


def active(s: TrackingSession) -> ActiveSession:
    return ActiveSession(s.id, s.camera_id, s.status, s.started_at, s.last_heartbeat_at, s.worker_id, s.worker_device)


# -- sessions --------------------------------------------------------------------------------------


def find_active(db: Session) -> ActiveSession | None:
    s = db.scalars(select(TrackingSession).where(TrackingSession.status != "ended")
                   .order_by(TrackingSession.started_at.desc())).first()  # fmt: skip
    return active(s) if s else None


def get_camera(db: Session, camera_id: uuid.UUID) -> Camera | None:
    return db.get(Camera, camera_id)


def create_session(db: Session, camera_id: uuid.UUID, now: datetime, worker_id: str | None = None,
                   worker_device: str | None = None) -> SessionOut:  # fmt: skip
    s = TrackingSession(camera_id=camera_id, status="starting", started_at=now, worker_id=worker_id,
                        worker_device=worker_device)  # fmt: skip
    db.add(s)
    db.flush()
    db.refresh(s, ["camera"])
    return session_out(s)


def get_session(db: Session, session_id: uuid.UUID) -> SessionOut | None:
    s = db.get(TrackingSession, session_id)
    return session_out(s) if s else None


def mark_started(db: Session, session_id: uuid.UUID, started_at: datetime, heartbeat_at: datetime) -> bool:
    """The worker opened the source. Its clock at video time 0 becomes the session start."""
    s = db.get(TrackingSession, session_id)
    if s is None or s.status == "ended":
        return False
    s.status, s.started_at, s.last_heartbeat_at = "running", started_at, heartbeat_at
    return True


def record_heartbeat(db: Session, session_id: uuid.UUID, at: datetime) -> None:
    db.execute(update(TrackingSession).where(TrackingSession.id == session_id, TrackingSession.status != "ended")
               .values(last_heartbeat_at=at))  # fmt: skip


def end_session(db: Session, session_id: uuid.UUID, reason: str, at: datetime,
                error: str | None = None) -> SessionOut | None:  # fmt: skip
    """End a session and close its open segments at `at` (the people become not monitored)."""
    s = db.get(TrackingSession, session_id)
    if s is None:
        return None
    if s.status != "ended":
        at = max(at, s.started_at)
        s.status, s.ended_at, s.end_reason, s.error = "ended", at, reason, error
        for seg in db.scalars(select(ActivitySegment).where(ActivitySegment.session_id == s.id,
                                                            ActivitySegment.ended_at.is_(None))):  # fmt: skip
            seg.ended_at = max(at, seg.started_at)
    return session_out(s)


# -- the face gallery --------------------------------------------------------------------------------


def _label_number(label: str) -> int:
    m = re.fullmatch(r"Person (\d+)", label)
    return int(m.group(1)) if m else 0


def gallery(db: Session) -> dict:
    """Everyone known, with fingerprints: sent to the worker with `start`."""
    persons = db.scalars(select(Person)).all()
    faces: dict[uuid.UUID, list[FaceEmbedding]] = {}
    for f in db.scalars(select(FaceEmbedding)):
        faces.setdefault(f.person_id, []).append(f)
    return {
        "next_number": max((_label_number(p.label) for p in persons), default=0) + 1,
        "persons": [
            {"id": str(p.id), "label": p.label,
             "embeddings": [{"vector": base64.b64encode(f.vector).decode(), "quality": f.quality}
                            for f in faces.get(p.id, [])]}
            for p in persons
        ],
    }  # fmt: skip


def _b64(value: str, what: str) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as e:
        raise Rejected(f"{what} is not valid base64") from e


class _Rows:
    """The rows a batch touches, loaded with one query per table, so saving costs a few round trips
    per batch instead of several per message (Neon is far from a laptop)."""

    def __init__(self, db: Session, msgs: list) -> None:
        segs = [m for m in msgs if isinstance(m, SegmentMsg)]
        ids, sids = [m.id for m in segs], {m.session_id for m in segs}
        self.segments = {s.id: s for s in db.scalars(select(ActivitySegment).where(ActivitySegment.id.in_(ids)))} \
            if ids else {}  # fmt: skip
        self.sessions = {s.id: s for s in db.scalars(select(TrackingSession).where(TrackingSession.id.in_(sids)))} \
            if sids else {}  # fmt: skip
        pids = ({m.person_id for m in segs if m.person_id} | {m.id for m in msgs if isinstance(m, PersonMsg)}
                | {s.person_id for s in self.segments.values() if s.person_id})  # fmt: skip
        self.persons = {p.id: p for p in db.scalars(select(Person).where(Person.id.in_(pids)))} if pids else {}


def save_batch(db: Session, msgs: list) -> list[str | None]:
    """Save person and segment messages in order, in one transaction. Returns, per message, None when
    saved (or harmlessly ignored) or the reason it was refused. A refused message changes nothing."""
    rows = _Rows(db, msgs)
    out: list[str | None] = []
    for m in msgs:
        try:
            (save_person if isinstance(m, PersonMsg) else save_segment)(db, m, rows)
            out.append(None)
        except Rejected as e:
            out.append(str(e))
    return out


def save_person(db: Session, m: PersonMsg, rows: _Rows) -> None:
    faces = None
    if m.embeddings is not None:
        faces = []
        for f in sorted(m.embeddings, key=lambda f: f.quality, reverse=True)[:MAX_FACES_PER_PERSON]:
            vec = _b64(f.vector, "a fingerprint")
            if len(vec) != EMBEDDING_BYTES:
                raise Rejected(f"a fingerprint must be {EMBEDDING_BYTES} bytes, got {len(vec)}")
            faces.append(FaceEmbedding(vector=vec, quality=f.quality))
    thumb = _b64(m.thumbnail, "the thumbnail") if m.thumbnail else None
    last = max(m.last_seen_at or m.first_seen_at, m.first_seen_at)

    p = rows.persons.get(m.id)
    if p is None:
        p = Person(id=m.id, label=m.label, thumbnail=thumb, first_seen_at=m.first_seen_at, last_seen_at=last)
        db.add(p)
        rows.persons[p.id] = p
    else:
        p.label = m.label
        p.first_seen_at = min(p.first_seen_at, m.first_seen_at)
        p.last_seen_at = max(p.last_seen_at, last)
        if thumb is not None:
            p.thumbnail = thumb
    if faces is not None:
        p.embeddings = faces  # replaces the old set (delete-orphan)


def save_segment(db: Session, m: SegmentMsg, rows: _Rows) -> str:
    """Insert or update one segment. Returns "saved", or "ignored" when it lies after its session ended."""
    s = rows.sessions.get(m.session_id)
    if s is None:
        raise Rejected(f"unknown session {m.session_id}")
    if m.person_id is not None and m.person_id not in rows.persons:
        raise Rejected(f"unknown person {m.person_id}: send person_created first")
    if m.ended_at is not None and m.ended_at < m.started_at:
        raise Rejected("ended_at is before started_at")

    started, ended = m.started_at, m.ended_at
    if s.status == "ended" and s.ended_at is not None:
        # The session was stopped or lost: keep only what happened before its end.
        if started >= s.ended_at:
            return "ignored"
        if ended is None or ended > s.ended_at:
            ended = s.ended_at

    seg = rows.segments.get(m.id)
    if seg is None:
        seg = ActivitySegment(id=m.id, person_id=m.person_id, session_id=s.id, camera_id=s.camera_id,
                              state=m.state, started_at=started, ended_at=ended)  # fmt: skip
        db.add(seg)
        rows.segments[seg.id] = seg
    else:
        if seg.state != m.state or seg.session_id != s.id:
            raise Rejected(f"segment {m.id} already exists with another state or session")
        if m.person_id is not None:  # identified late: the whole segment moves to the person
            seg.person_id = m.person_id
        if ended is not None:  # the worker's own end time beats the backend's session-end close
            seg.ended_at = ended

    if seg.person_id is not None:  # keep "last seen" current
        p = rows.persons[seg.person_id]
        seen = seg.started_at if seg.state == "away" else (seg.ended_at or seg.started_at)
        if seen > p.last_seen_at:
            p.last_seen_at = seen
    return "saved"
