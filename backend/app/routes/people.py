"""Dashboard numbers: people, their timelines and daily totals, and the overview."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import reports
from ..config import Settings
from ..deps import DayQuery, current_user, get_db, get_settings
from ..models import ActivitySegment, Person, TrackingSession
from ..schemas import (
    DailyOut,
    DayTotals,
    OverviewOut,
    PeopleOut,
    PersonOut,
    RankedPerson,
    TimelineOut,
    TimelineSegment,
)

router = APIRouter(prefix="/api", tags=["people"], dependencies=[Depends(current_user)])


def _cap(settings: Settings) -> timedelta:
    return timedelta(minutes=settings.away_cap_minutes)


def _natural(label: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", label)]


def _current_states(db: Session, now: datetime, cap: timedelta) -> dict[uuid.UUID, tuple[str, datetime]]:
    """From the open segments of the running session. Away longer than the cap shows as "left"."""
    rows = db.execute(
        select(ActivitySegment.person_id, ActivitySegment.state, ActivitySegment.started_at)
        .join(TrackingSession, TrackingSession.id == ActivitySegment.session_id)
        .where(ActivitySegment.ended_at.is_(None), ActivitySegment.person_id.is_not(None),
               TrackingSession.status != "ended")
        .order_by(ActivitySegment.started_at)
    )  # fmt: skip
    out = {}
    for pid, state, since in rows:
        out[pid] = ("left" if state == "away" and now - since > cap else state, since)
    return out


def _day_spans(db: Session, q: DayQuery, cap: timedelta, now: datetime, **filters) -> list[reports.Span]:
    lo, hi = reports.day_window(q.day, q.tz)
    segs = reports.load_segments(db, lo, hi, cap, **filters)
    return reports.clip(reports.to_spans(segs, now, cap), lo, hi)


def _person_out(p: Person, states: dict, spans: list[reports.Span]) -> PersonOut:
    state, since = states.get(p.id, ("not_monitored", None))
    return PersonOut(id=p.id, label=p.label, current_state=state, state_since=since, first_seen_at=p.first_seen_at,
                     last_seen_at=p.last_seen_at, has_thumbnail=p.thumbnail is not None,
                     totals=reports.totals(spans))  # fmt: skip


def _get_person(db: Session, person_id: uuid.UUID) -> Person:
    p = db.get(Person, person_id)
    if p is None:
        raise HTTPException(404, "Person not found")
    return p


@router.get("/people", response_model=PeopleOut)
def people(q: DayQuery = Depends(), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Everyone known, with the day's totals. People with no time that day are included (all zero)."""
    now, cap = datetime.now(UTC), _cap(settings)
    spans = _day_spans(db, q, cap, now)
    by_person: dict = {}
    for s in spans:
        by_person.setdefault(s.person_id, []).append(s)
    states = _current_states(db, now, cap)
    persons = sorted(db.scalars(select(Person)), key=lambda p: _natural(p.label))
    return PeopleOut(date=q.day.isoformat(), timezone=q.tz_name,
                     people=[_person_out(p, states, by_person.get(p.id, [])) for p in persons],
                     unidentified=reports.totals(by_person.get(None, [])))  # fmt: skip


@router.get("/people/{person_id}", response_model=PersonOut)
def person(person_id: uuid.UUID, q: DayQuery = Depends(), db: Session = Depends(get_db),
           settings: Settings = Depends(get_settings)):  # fmt: skip
    p = _get_person(db, person_id)
    now, cap = datetime.now(UTC), _cap(settings)
    return _person_out(p, _current_states(db, now, cap), _day_spans(db, q, cap, now, person_id=p.id))


@router.get("/people/{person_id}/thumbnail")
def thumbnail(person_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    p = _get_person(db, person_id)
    if p.thumbnail is None:
        raise HTTPException(404, "No thumbnail")
    return Response(p.thumbnail, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


@router.get("/people/{person_id}/timeline", response_model=TimelineOut)
def timeline(person_id: uuid.UUID, q: DayQuery = Depends(), db: Session = Depends(get_db),
             settings: Settings = Depends(get_settings)):  # fmt: skip
    """The day as segments, for the coloured timeline bars."""
    p = _get_person(db, person_id)
    spans = _day_spans(db, q, _cap(settings), datetime.now(UTC), person_id=p.id)
    segs = [TimelineSegment(state=s.state, start=s.start, end=s.end, open=s.open, capped=s.capped,
                            camera_id=s.camera_id, session_id=s.session_id) for s in spans]  # fmt: skip
    return TimelineOut(date=q.day.isoformat(), timezone=q.tz_name, segments=segs, totals=reports.totals(spans))


@router.get("/people/{person_id}/daily", response_model=DailyOut)
def daily(person_id: uuid.UUID, days: int = Query(7, ge=1, le=90), q: DayQuery = Depends(),
          db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):  # fmt: skip
    """Totals per day for the `days` days ending on `date` (oldest first)."""
    p = _get_person(db, person_id)
    return _daily(db, q, days, _cap(settings), person_id=p.id)


def _daily(db: Session, q: DayQuery, days: int, cap: timedelta, person_id: uuid.UUID | None = None) -> DailyOut:
    """Totals per day for the `days` days ending on `q.day`: one person's, or everyone's (Unidentified too)."""
    first = q.day - timedelta(days=days - 1)
    lo, _ = reports.day_window(first, q.tz)
    _, hi = reports.day_window(q.day, q.tz)
    spans = reports.to_spans(reports.load_segments(db, lo, hi, cap, person_id=person_id), datetime.now(UTC), cap)
    out = []
    for i in range(days):
        d = first + timedelta(days=i)
        dlo, dhi = reports.day_window(d, q.tz)
        out.append(DayTotals(date=d.isoformat(), totals=reports.totals(reports.clip(spans, dlo, dhi))))
    return DailyOut(timezone=q.tz_name, days=out)


@router.get("/overview/daily", response_model=DailyOut)
def overview_daily(days: int = Query(7, ge=1, le=90), q: DayQuery = Depends(), db: Session = Depends(get_db),
                   settings: Settings = Depends(get_settings)):  # fmt: skip
    """Everyone's totals per day for the `days` days ending on `date` (oldest first): the Overview's trends."""
    return _daily(db, q, days, _cap(settings))


@router.get("/overview", response_model=OverviewOut)
def overview(q: DayQuery = Depends(), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """The day's totals for everyone, and people ranked by active %."""
    spans = _day_spans(db, q, _cap(settings), datetime.now(UTC))
    by_person: dict = {}
    for s in spans:
        by_person.setdefault(s.person_id, []).append(s)
    labels = dict(db.execute(select(Person.id, Person.label).where(Person.id.in_([k for k in by_person if k]))).all())
    ranked = [RankedPerson(id=pid, label=labels[pid], totals=reports.totals(ss))
              for pid, ss in by_person.items() if pid is not None]  # fmt: skip
    ranked.sort(key=lambda r: (r.totals.active_pct is None, -(r.totals.active_pct or 0), _natural(r.label)))
    return OverviewOut(date=q.day.isoformat(), timezone=q.tz_name, totals=reports.totals(spans), people=ranked,
                       unidentified=reports.totals(by_person.get(None, [])))  # fmt: skip
