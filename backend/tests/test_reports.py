"""Turning segments into time: days in the viewer's timezone, open segments, the away cap."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from app import reports
from app.reports import clip, day_window, to_spans, totals, zone

CAP = timedelta(minutes=30)
S, C = uuid.uuid4(), uuid.uuid4()


def seg(state, start, end, person=None):
    return SimpleNamespace(state=state, started_at=start, ended_at=end, person_id=person, session_id=S, camera_id=C)


def t(h, m=0, s=0):
    return datetime(2026, 12, 4, h, m, s, tzinfo=UTC)


def test_totals_and_active_pct():
    spans = to_spans([seg("working", t(9), t(11)), seg("phone", t(11), t(11, 30)), seg("idle", t(11, 30), t(12))],
                     now=t(13), away_cap=CAP)  # fmt: skip
    tot = totals(spans)
    assert (tot.working, tot.phone, tot.idle, tot.away) == (7200, 1800, 1800, 0)
    assert tot.active_seconds == 7200 and tot.inactive_seconds == 3600 and tot.active_pct == 66.7
    assert totals([]).active_pct is None


def test_open_segment_runs_to_now():
    (s,) = to_spans([seg("working", t(9), None)], now=t(9, 10), away_cap=CAP)
    assert s.seconds == 600 and s.open


def test_away_is_capped():
    spans = to_spans([seg("away", t(9), t(17)), seg("away", t(9), t(9, 20)), seg("away", t(10), None)],
                     now=t(12), away_cap=CAP)  # fmt: skip
    assert [(s.seconds, s.capped) for s in spans] == [(1800, True), (1200, False), (1800, True)]


def test_day_window_in_a_timezone():
    lo, hi = day_window(date(2026, 12, 4), zone("Asia/Kolkata"))
    assert lo == datetime(2026, 12, 3, 18, 30, tzinfo=UTC) and hi - lo == timedelta(days=1)
    lo, hi = day_window(date(2026, 3, 8), zone("America/New_York"))  # clocks go forward: a 23-hour day
    assert hi - lo == timedelta(hours=23)
    with pytest.raises(ValueError):
        zone("Mars/Olympus")


def test_segment_across_midnight_is_split():
    tz = zone("Asia/Kolkata")
    s = to_spans([seg("working", t(17), t(20))], now=t(21), away_cap=CAP)  # 22:30 to 01:30 in India
    d1 = clip(s, *day_window(date(2026, 12, 4), tz))
    d2 = clip(s, *day_window(date(2026, 12, 5), tz))
    assert totals(d1).working == 5400 and totals(d2).working == 5400


def test_people_endpoint_uses_the_timezone(client, auth, app):
    from app.models import ActivitySegment, Camera, Person, TrackingSession

    pid = uuid.uuid4()
    with app.state.sessionmaker.begin() as db:
        cam = Camera(name="c", source_type="file", source_uri="x")
        db.add(cam)
        db.flush()
        ses = TrackingSession(camera_id=cam.id, status="ended", started_at=t(17), ended_at=t(20), end_reason="stopped")
        db.add_all([ses, Person(id=pid, label="Person 1", first_seen_at=t(17), last_seen_at=t(20))])
        db.flush()
        db.add(ActivitySegment(id=uuid.uuid4(), person_id=pid, session_id=ses.id, camera_id=cam.id, state="working",
                               started_at=t(17), ended_at=t(20)))  # fmt: skip
    utc = client.get("/api/people", params={"date": "2026-12-04", "tz": "UTC"}, headers=auth).json()
    ist = client.get("/api/people", params={"date": "2026-12-04", "tz": "Asia/Kolkata"}, headers=auth).json()
    assert utc["people"][0]["totals"]["working"] == 10800
    assert ist["people"][0]["totals"]["working"] == 5400
    daily = client.get(f"/api/people/{pid}/daily", params={"date": "2026-12-05", "days": 3, "tz": "Asia/Kolkata"},
                       headers=auth).json()  # fmt: skip
    assert [(d["date"], d["totals"]["working"]) for d in daily["days"]] == [
        ("2026-12-03", 0), ("2026-12-04", 5400), ("2026-12-05", 5400)]  # fmt: skip
    ov = client.get("/api/overview", params={"date": "2026-12-04", "tz": "UTC"}, headers=auth).json()
    assert ov["people"][0]["label"] == "Person 1" and ov["totals"]["active_pct"] == 100.0
    assert client.get("/api/people", params={"tz": "Nowhere/Land"}, headers=auth).status_code == 422


def test_overview_daily_adds_up_everyone(client, auth, app):
    """The Overview's trends: everyone's time per day, the Unidentified bucket included."""
    from app.models import ActivitySegment, Camera, Person, TrackingSession

    pid = uuid.uuid4()
    with app.state.sessionmaker.begin() as db:
        cam = Camera(name="c", source_type="file", source_uri="x")
        db.add(cam)
        db.flush()
        ses = TrackingSession(camera_id=cam.id, status="ended", started_at=t(17), ended_at=t(21), end_reason="stopped")
        db.add_all([ses, Person(id=pid, label="Person 1", first_seen_at=t(17), last_seen_at=t(20))])
        db.flush()
        db.add_all([
            ActivitySegment(id=uuid.uuid4(), person_id=pid, session_id=ses.id, camera_id=cam.id, state="working",
                            started_at=t(17), ended_at=t(20)),
            ActivitySegment(id=uuid.uuid4(), person_id=None, session_id=ses.id, camera_id=cam.id, state="phone",
                            started_at=t(20), ended_at=t(20, 30)),
        ])  # fmt: skip
    daily = client.get("/api/overview/daily", params={"date": "2026-12-05", "days": 3, "tz": "Asia/Kolkata"},
                       headers=auth).json()  # fmt: skip
    assert [(d["date"], d["totals"]["working"], d["totals"]["phone"]) for d in daily["days"]] == [
        ("2026-12-03", 0, 0), ("2026-12-04", 5400, 0), ("2026-12-05", 5400, 1800)]  # fmt: skip
    assert daily["timezone"] == "Asia/Kolkata"
    assert client.get("/api/overview/daily", params={"days": 91}, headers=auth).status_code == 422


def test_load_segments_finds_overlaps(app):
    from app.models import ActivitySegment, Camera, TrackingSession

    with app.state.sessionmaker.begin() as db:
        cam = Camera(name="c", source_type="file", source_uri="x")
        db.add(cam)
        db.flush()
        ses = TrackingSession(camera_id=cam.id, status="running", started_at=t(0))
        db.add(ses)
        db.flush()
        for a, b in [(t(1), t(2)), (t(8), t(10)), (t(9, 30), None), (t(11), t(12))]:
            db.add(ActivitySegment(id=uuid.uuid4(), session_id=ses.id, camera_id=cam.id, state="idle",
                                   started_at=a, ended_at=b))  # fmt: skip
    with app.state.sessionmaker() as db:
        got = reports.load_segments(db, t(9), t(11), CAP)
        assert sorted(s.started_at for s in got) == [t(8), t(9, 30)]
