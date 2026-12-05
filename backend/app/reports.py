"""Turning stored segments into time: cut to a day, open segments run to now, away is capped.

Rules (docs/ARCHITECTURE.md section 7):
- A day's totals are the sum of segment time inside that day, in the viewer's timezone.
- An open segment (its session still running) counts up to now.
- Away counts for at most `away_cap` (30 min): after that the person has "left for the day", so a
  visitor's away time doesn't keep growing all day. The stored segment is not changed.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .models import ACTIVE_STATES, STATES, ActivitySegment
from .schemas import Totals


@dataclass(frozen=True)
class Span:
    state: str
    start: datetime
    end: datetime
    open: bool
    capped: bool
    person_id: uuid.UUID | None
    session_id: uuid.UUID
    camera_id: uuid.UUID

    @property
    def seconds(self) -> float:
        return (self.end - self.start).total_seconds()


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ValueError(f"unknown timezone {name!r}") from e


def day_window(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Local midnight to the next local midnight, in UTC (23 or 25 hours on DST days)."""
    lo = datetime.combine(day, time(0), tz)
    hi = datetime.combine(day + timedelta(days=1), time(0), tz)
    return lo.astimezone(UTC), hi.astimezone(UTC)


def to_spans(segments: Iterable[ActivitySegment], now: datetime, away_cap: timedelta) -> list[Span]:
    out = []
    for s in segments:
        end = s.ended_at or now
        capped = False
        if s.state == "away" and end - s.started_at > away_cap:
            end, capped = s.started_at + away_cap, True
        if end > s.started_at:
            out.append(Span(s.state, s.started_at, end, s.ended_at is None, capped, s.person_id, s.session_id,
                            s.camera_id))  # fmt: skip
    return out


def clip(spans: Iterable[Span], lo: datetime, hi: datetime) -> list[Span]:
    out = []
    for s in spans:
        a, b = max(s.start, lo), min(s.end, hi)
        if b > a:
            out.append(Span(s.state, a, b, s.open and b == s.end, s.capped and b == s.end, s.person_id,
                            s.session_id, s.camera_id))  # fmt: skip
    return out


def totals(spans: Iterable[Span]) -> Totals:
    by = dict.fromkeys(STATES, 0.0)
    for s in spans:
        by[s.state] += s.seconds
    active = sum(by[k] for k in ACTIVE_STATES)
    inactive = sum(v for k, v in by.items() if k not in ACTIVE_STATES)
    pct = round(100 * active / (active + inactive), 1) if active + inactive > 0 else None
    return Totals(**{k: round(v, 1) for k, v in by.items()}, active_seconds=round(active, 1),
                  inactive_seconds=round(inactive, 1), active_pct=pct)  # fmt: skip


def load_segments(db: Session, lo: datetime, hi: datetime, away_cap: timedelta, person_id=None,
                  any_person: bool = True) -> list[ActivitySegment]:  # fmt: skip
    """Segments that may overlap [lo, hi). Away segments are looked back only as far as the cap."""
    q = select(ActivitySegment).where(
        ActivitySegment.started_at < hi,
        ActivitySegment.started_at >= lo - max(away_cap, timedelta(days=2)),  # nothing runs for days
        or_(ActivitySegment.ended_at.is_(None), ActivitySegment.ended_at > lo),
    )
    if person_id is not None:
        q = q.where(ActivitySegment.person_id == person_id)
    elif not any_person:
        q = q.where(ActivitySegment.person_id.is_(None))
    return list(db.scalars(q.order_by(ActivitySegment.started_at)))
