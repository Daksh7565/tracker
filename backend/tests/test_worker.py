"""The worker WebSocket and camera control, end to end through the app (SQLite)."""

from __future__ import annotations

import contextlib
import time
import uuid
from datetime import timedelta

import pytest
from conftest import ago, hello, iso, now, person_msg, segment_msg, worker_headers
from starlette.websockets import WebSocketDisconnect


_open: list = []  # worker sockets still open; closed after each test, so a failed test can't hang the run


@pytest.fixture(autouse=True)
def _close_sockets(client):
    yield
    while _open:
        close(_open[-1])


def connect(client, session_id=None, features=None):
    ws = client.websocket_connect("/ws/worker", headers=worker_headers())
    ws.__enter__()
    _open.append(ws)
    ws.send_json(hello(session_id, features))
    return ws


def close(ws) -> None:
    if ws in _open:
        _open.remove(ws)
        with contextlib.suppress(Exception):
            ws.__exit__(None, None, None)


def start(client, auth, ws, camera_id, **body):
    r = client.post(f"/api/cameras/{camera_id}/start", headers=auth, json=body or None)
    assert r.status_code == 200, r.text
    msg = ws.receive_json()
    assert msg["type"] == "start"
    return msg


def send_ok(ws, msg) -> None:
    ws.send_json(msg)
    reply = ws.receive_json()
    assert reply == {"type": "ack", "msg_ids": [msg["msg_id"]]}, reply


def send_nack(ws, msg) -> str:
    ws.send_json(msg)
    reply = ws.receive_json()
    assert reply["type"] == "nack" and reply["msg_id"] == msg.get("msg_id"), reply
    return reply["error"]


def running(client, auth, ws, camera_id, t0):
    """Start the camera and report it started at t0; returns the session id."""
    sid = start(client, auth, ws, camera_id)["session_id"]
    ws.send_json({"type": "started", "session_id": sid, "started_at": iso(t0)})
    return sid


def people(client, auth) -> dict:
    r = client.get("/api/people", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


# -- connecting ------------------------------------------------------------------------------------------


def test_worker_needs_the_token(client):
    bad = worker_headers("wrong" * 10)
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws/worker", headers=bad) as ws:
        ws.receive_text()
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws/worker") as ws:
        ws.receive_text()


def test_first_message_must_be_hello(client):
    with client.websocket_connect("/ws/worker", headers=worker_headers()) as ws:
        ws.send_json({"type": "heartbeat"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
        assert e.value.code == 4400


def test_start_needs_a_worker(client, auth, camera):
    r = client.post(f"/api/cameras/{camera['id']}/start", headers=auth)
    assert r.status_code == 409
    assert "No worker" in r.json()["detail"]


def test_status_shows_worker_and_session(client, auth, camera):
    assert client.get("/api/status", headers=auth).json() == {"worker": {"connected": False, "worker_id": None,
        "version": None, "device": None, "connected_at": None, "last_heartbeat_at": None, "fps": None,
        "queue": None, "videos": [], "devices": []}, "session": None, "last_devices": None}  # fmt: skip
    ws = connect(client)
    sid = running(client, auth, ws, camera["id"], ago(10))
    ws.send_json({"type": "heartbeat", "session_id": sid, "fps": 9.5, "queue": 0})
    send_ok(ws, person_msg(uuid.uuid4(), "Person 1", ago(5)))  # processed in order: the heartbeat is in
    st = client.get("/api/status", headers=auth).json()
    assert st["worker"]["connected"] and st["worker"]["worker_id"] == "test-worker" and st["worker"]["fps"] == 9.5
    assert st["session"]["status"] == "running" and st["session"]["camera_name"] == "Desk cam"
    assert (st["session"]["worker_id"], st["session"]["worker_device"]) == ("test-worker", "cpu")
    close(ws)
    s = client.get("/api/sessions", headers=auth).json()[0]  # still known once the worker has gone
    assert (s["id"], s["worker_id"], s["worker_device"]) == (sid, "test-worker", "cpu")


def test_worker_reports_its_videos(client, auth):
    ws = client.websocket_connect("/ws/worker", headers=worker_headers())
    ws.__enter__()
    _open.append(ws)
    ws.send_json(hello() | {"videos": ["a.mp4", "desk/b.mp4"]})
    send_nack(ws, {"type": "nope", "msg_id": None})  # a round trip, so the hello has been handled
    assert client.get("/api/status", headers=auth).json()["worker"]["videos"] == ["a.mp4", "desk/b.mp4"]
    ws.send_json({"type": "videos", "videos": ["c.mp4"]})
    send_nack(ws, {"type": "nope", "msg_id": None})
    assert client.get("/api/status", headers=auth).json()["worker"]["videos"] == ["c.mp4"]
    assert "videos" in send_nack(ws, {"type": "videos", "videos": ["x" * 501], "msg_id": None})
    close(ws)
    assert client.get("/api/status", headers=auth).json()["worker"]["videos"] == []


def test_worker_reports_its_cameras(client, auth):
    ws = connect(client)
    ws.send_json(hello() | {"devices": ["Integrated Webcam", "OBS Virtual Camera"]})
    send_nack(ws, {"type": "nope", "msg_id": None})
    assert client.get("/api/status", headers=auth).json()["worker"]["devices"] == ["Integrated Webcam",
                                                                                   "OBS Virtual Camera"]  # fmt: skip
    ws.send_json({"type": "devices", "devices": ["Integrated Webcam"]})
    send_nack(ws, {"type": "nope", "msg_id": None})
    assert client.get("/api/status", headers=auth).json()["worker"]["devices"] == ["Integrated Webcam"]
    assert "devices" in send_nack(ws, {"type": "devices", "devices": ["x" * 201], "msg_id": None})
    close(ws)
    assert client.get("/api/status", headers=auth).json()["worker"]["devices"] == []


def test_the_last_camera_list_is_kept_when_the_worker_leaves(client, auth):
    def status():
        return client.get("/api/status", headers=auth).json()

    assert status()["last_devices"] is None  # no worker has reported any
    ws = connect(client)
    ws.send_json(hello() | {"devices": ["Integrated Webcam", "OBS Virtual Camera"]})
    send_nack(ws, {"type": "nope", "msg_id": None})
    assert status()["last_devices"] is None  # while a worker is connected, its own list is the one to use
    close(ws)
    kept = status()["last_devices"]
    assert (kept["worker_id"], kept["devices"]) == ("test-worker", ["Integrated Webcam", "OBS Virtual Camera"])
    ws = connect(client)  # a worker with no camera, like Colab, comes and goes
    close(ws)
    assert status()["last_devices"]["devices"] == ["Integrated Webcam", "OBS Virtual Camera"]


def test_a_camera_on_the_worker_is_started_by_name(client, auth):
    r = client.post("/api/cameras", headers=auth,
                    json={"name": "Webcam", "source_type": "device", "source_uri": "OBS Virtual Camera"})  # fmt: skip
    assert r.status_code == 201, r.text
    ws = connect(client)
    msg = start(client, auth, ws, r.json()["id"])
    assert msg["camera"]["source_type"] == "device" and msg["camera"]["source_uri"] == "OBS Virtual Camera"
    bad = client.post("/api/cameras", headers=auth, json={"name": "X", "source_type": "usb", "source_uri": "0"})
    assert bad.status_code == 422


# -- a whole session -------------------------------------------------------------------------------------


def test_session_saves_people_and_time(client, auth, camera):
    ws = connect(client)
    msg = start(client, auth, ws, camera["id"], loop=True)
    assert msg["camera"]["source_uri"] == "/videos/a.mp4" and msg["settings"] == {"loop": True}
    assert msg["gallery"] == {"next_number": 1, "persons": []}
    sid = msg["session_id"]
    t0 = ago(100)
    ws.send_json({"type": "started", "session_id": sid, "started_at": iso(t0)})

    p1 = uuid.uuid4()
    send_ok(ws, person_msg(p1, "Person 1", t0))
    work, phone, unid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    send_ok(ws, segment_msg(sid, work, "working", t0, kind="segment_opened", person=p1))
    closed = segment_msg(sid, work, "working", t0, t0 + timedelta(seconds=40), person=p1)
    send_ok(ws, closed)
    send_ok(ws, closed)  # sent twice (a reconnect): counted once
    send_ok(ws, segment_msg(sid, phone, "phone", t0 + timedelta(seconds=40), person=p1))  # still open
    send_ok(ws, segment_msg(sid, unid, "idle", t0 + timedelta(seconds=10), t0 + timedelta(seconds=30)))

    data = people(client, auth)
    (p,) = data["people"]
    assert p["label"] == "Person 1" and p["current_state"] == "phone" and p["has_thumbnail"]
    assert p["totals"]["working"] == 40
    assert 59 <= p["totals"]["phone"] <= 62  # open: counts up to now
    assert data["unidentified"]["idle"] == 20
    assert client.get(f"/api/people/{p1}/thumbnail", headers=auth).content.startswith(b"\xff\xd8")

    r = client.post(f"/api/cameras/{camera['id']}/stop", headers=auth)
    assert r.status_code == 200 and r.json()["end_reason"] == "stopped"
    assert ws.receive_json() == {"type": "stop", "session_id": sid, "reason": "stopped"}
    ended_at = r.json()["ended_at"]

    # The worker closes its open segment a moment after the stop: kept only up to the session end.
    send_ok(ws, segment_msg(sid, phone, "phone", t0 + timedelta(seconds=40), now() + timedelta(seconds=5), person=p1))
    tl = client.get(f"/api/people/{p1}/timeline", headers=auth).json()
    assert [s["state"] for s in tl["segments"]] == ["working", "phone"]
    assert tl["segments"][1]["end"] == ended_at
    p = people(client, auth)["people"][0]
    assert p["current_state"] == "not_monitored"

    # The next start carries the gallery, and numbering carries on.
    msg = start(client, auth, ws, camera["id"])
    assert msg["gallery"]["next_number"] == 2
    (g,) = msg["gallery"]["persons"]
    assert g["id"] == str(p1) and len(g["embeddings"]) == 2
    close(ws)


def test_switching_cameras_stops_the_first(client, auth, camera):
    cam2 = client.post("/api/cameras", json={"name": "Cam 2", "source_type": "file", "source_uri": "/b.mp4"},
                       headers=auth).json()  # fmt: skip
    ws = connect(client)
    s1 = start(client, auth, ws, camera["id"])["session_id"]
    r = client.post(f"/api/cameras/{cam2['id']}/start", headers=auth)
    assert r.status_code == 200
    assert ws.receive_json() == {"type": "stop", "session_id": s1, "reason": "switched"}
    assert ws.receive_json()["type"] == "start"
    sessions = client.get("/api/sessions", headers=auth).json()
    assert [(s["camera_name"], s["end_reason"]) for s in sessions] == [("Cam 2", None), ("Desk cam", "switched")]
    cams = {c["name"]: c["running"] for c in client.get("/api/cameras", headers=auth).json()}
    assert cams == {"Desk cam": False, "Cam 2": True}
    # starting the running camera again changes nothing
    assert client.post(f"/api/cameras/{cam2['id']}/start", headers=auth).json()["id"] == r.json()["id"]
    close(ws)


def test_late_identification_moves_time_to_the_person(client, auth, camera):
    ws = connect(client)
    t0 = ago(60)
    sid = running(client, auth, ws, camera["id"], t0)
    seg = uuid.uuid4()
    send_ok(ws, segment_msg(sid, seg, "working", t0, t0 + timedelta(seconds=30)))  # no face yet
    assert people(client, auth)["unidentified"]["working"] == 30
    p1 = uuid.uuid4()
    send_ok(ws, person_msg(p1, "Person 1", t0))
    send_ok(ws, segment_msg(sid, seg, "working", t0, t0 + timedelta(seconds=30), person=p1))  # face found later
    data = people(client, auth)
    assert data["unidentified"]["working"] == 0 and data["people"][0]["totals"]["working"] == 30
    close(ws)


def test_person_updated_replaces_fingerprints(client, auth, camera, app):
    ws = connect(client)
    running(client, auth, ws, camera["id"], ago(10))
    p1 = uuid.uuid4()
    send_ok(ws, person_msg(p1, "Person 1", ago(9), faces=2))
    send_ok(ws, person_msg(p1, "Person 1", ago(9), faces=5, kind="person_updated"))
    from app.models import FaceEmbedding

    with app.state.sessionmaker() as db:
        assert db.query(FaceEmbedding).filter_by(person_id=p1).count() == 5
    close(ws)


def test_bad_messages_are_refused(client, auth, camera):
    ws = connect(client)
    t0 = ago(30)
    sid = running(client, auth, ws, camera["id"], t0)
    assert "unknown person" in send_nack(ws, segment_msg(sid, uuid.uuid4(), "idle", t0, person=uuid.uuid4()))
    assert "unknown session" in send_nack(ws, segment_msg(uuid.uuid4(), uuid.uuid4(), "idle", t0))
    assert "state" in send_nack(ws, segment_msg(sid, uuid.uuid4(), "sleeping", t0))
    assert "before" in send_nack(ws, segment_msg(sid, uuid.uuid4(), "idle", t0, t0 - timedelta(seconds=1)))
    bad = person_msg(uuid.uuid4(), "Person 1", t0)
    bad["embeddings"][0]["vector"] = "not base64!!"
    assert "base64" in send_nack(ws, bad)
    short = person_msg(uuid.uuid4(), "Person 1", t0)
    short["embeddings"][0]["vector"] = "AAAA"
    assert "512 bytes" in send_nack(ws, short)
    naive = segment_msg(sid, uuid.uuid4(), "idle", t0)
    naive["started_at"] = "2026-12-04T10:00:00"  # no timezone
    assert "started_at" in send_nack(ws, naive)
    seg = uuid.uuid4()
    send_ok(ws, segment_msg(sid, seg, "idle", t0))
    assert "another state" in send_nack(ws, segment_msg(sid, seg, "working", t0))
    ws.send_text("{not json")
    assert ws.receive_json()["error"] == "not JSON"
    close(ws)


def test_burst_with_duplicates_and_a_bad_message(client, auth, camera):
    """Sent without waiting (as after a reconnect): saved in batches, in order; one bad message spoils nothing."""
    ws = connect(client)
    t0 = ago(60)
    sid = running(client, auth, ws, camera["id"], t0)
    p, seg, seg2 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    msgs = [
        person_msg(p, "Person 1", t0),
        segment_msg(sid, seg, "working", t0, person=p),
        segment_msg(sid, seg, "working", t0, t0 + timedelta(seconds=10), person=p),
        segment_msg(sid, seg, "working", t0, t0 + timedelta(seconds=10), person=p),  # duplicate
        segment_msg(sid, uuid.uuid4(), "idle", t0, person=uuid.uuid4()),  # unknown person
        segment_msg(sid, seg2, "idle", t0 + timedelta(seconds=10), t0 + timedelta(seconds=25)),
    ]
    for m in msgs:
        ws.send_json(m)
    acked, nacked = set(), set()
    while len(acked) + len(nacked) < len(msgs):
        r = ws.receive_json()
        if r["type"] == "ack":
            acked |= set(r["msg_ids"])
        else:
            nacked.add(r["msg_id"])
    assert nacked == {msgs[4]["msg_id"]}
    data = people(client, auth)
    assert data["people"][0]["totals"]["working"] == 10 and data["unidentified"]["idle"] == 15
    close(ws)


def test_segment_after_the_session_ended_is_dropped(client, auth, camera):
    ws = connect(client)
    t0 = ago(30)
    sid = running(client, auth, ws, camera["id"], t0)
    client.post(f"/api/cameras/{camera['id']}/stop", headers=auth)
    ws.receive_json()  # stop
    send_ok(ws, segment_msg(sid, uuid.uuid4(), "idle", now() + timedelta(seconds=1)))  # acked, not stored
    assert people(client, auth)["unidentified"]["idle"] == 0
    close(ws)


# -- dropping and reconnecting --------------------------------------------------------------------------


def test_reconnect_resumes_the_session(client, auth, camera):
    ws = connect(client)
    t0 = ago(30)
    sid = running(client, auth, ws, camera["id"], t0)
    seg = segment_msg(sid, uuid.uuid4(), "working", t0, t0 + timedelta(seconds=10))
    send_ok(ws, seg)
    close(ws)  # connection drops

    ws = connect(client, session_id=sid)  # the worker kept going; it says which session it is in
    send_ok(ws, seg)  # re-sent from its buffer: no double count
    assert client.get("/api/status", headers=auth).json()["session"]["id"] == sid
    assert people(client, auth)["unidentified"]["working"] == 10
    close(ws)


def test_reconnect_to_an_ended_session_gets_stop(client, auth, camera):
    old = str(uuid.uuid4())
    ws = connect(client, session_id=old)
    assert ws.receive_json() == {"type": "stop", "session_id": old, "reason": "ended"}
    close(ws)


def test_restarted_worker_ends_the_session(client, auth, camera):
    ws = connect(client)
    sid = running(client, auth, ws, camera["id"], ago(30))
    close(ws)
    ws = connect(client)  # no session: it lost its state
    send_ok(ws, person_msg(uuid.uuid4(), "Person 1", ago(1)))  # a reply means the hello was handled
    s = client.get("/api/sessions", headers=auth).json()[0]
    assert s["id"] == sid and s["end_reason"] == "worker_lost"
    close(ws)


def test_no_heartbeat_ends_the_session_at_the_last_one(client, auth, camera, app):
    ws = connect(client)
    t0 = ago(120)
    sid = running(client, auth, ws, camera["id"], t0)
    ws.send_json({"type": "heartbeat", "session_id": sid})
    seg = uuid.uuid4()
    send_ok(ws, segment_msg(sid, seg, "working", t0))  # still open
    hub = app.state.hub
    last = hub.active.last_heartbeat_at
    client.portal.call(hub.check_worker_lost, last + timedelta(seconds=59))
    assert hub.active is not None  # not yet
    client.portal.call(hub.check_worker_lost, last + timedelta(seconds=61))
    assert hub.active is None
    assert ws.receive_json() == {"type": "stop", "session_id": sid, "reason": "worker_lost"}
    assert client.get("/api/sessions", headers=auth).json()[0]["end_reason"] == "worker_lost"
    # the open segment is closed at the last heartbeat, not at the timeout
    assert people(client, auth)["unidentified"]["working"] == pytest.approx((last - t0).total_seconds(), abs=0.1)
    close(ws)


def test_video_ended_and_worker_error_end_the_session(client, auth, camera):
    ws = connect(client)
    sid = running(client, auth, ws, camera["id"], ago(30))
    ws.send_json({"type": "video_ended", "session_id": sid})
    send_ok(ws, person_msg(uuid.uuid4(), "Person 1", ago(20)))  # sync point
    assert client.get("/api/sessions", headers=auth).json()[0]["end_reason"] == "video_ended"
    sid = running(client, auth, ws, camera["id"], ago(5))
    ws.send_json({"type": "error", "session_id": sid, "message": "cannot open /videos/a.mp4"})
    send_ok(ws, person_msg(uuid.uuid4(), "Person 2", ago(4)))
    s = client.get("/api/sessions", headers=auth).json()[0]
    assert s["end_reason"] == "error" and "cannot open" in s["error"]
    close(ws)


def test_newer_worker_replaces_older(client, auth, camera):
    a = connect(client)
    b = connect(client)
    with pytest.raises(WebSocketDisconnect) as e:
        a.receive_text()
    assert e.value.code == 4000 and e.value.reason == "replaced by worker test-worker"  # the old one stops
    close(a)  # the old client answers the close
    start(client, auth, b, camera["id"])  # commands go to the new one


# -- browsers --------------------------------------------------------------------------------------------


def _until(ws, kind, check=lambda m: True):
    """The first message of this type that passes `check` (status messages can arrive in any number)."""
    for _ in range(50):
        m = ws.receive_json()
        if m["type"] == kind and check(m):
            return m
    raise AssertionError(f"no matching {kind} message")


def test_browser_needs_login(client):
    with client.websocket_connect("/ws/live") as br:
        br.send_json({"type": "auth", "token": "junk"})
        with pytest.raises(WebSocketDisconnect) as e:
            br.receive_text()
        assert e.value.code == 4401


def test_browser_gets_status_live_state_and_frames(client, auth, camera):
    ws = connect(client)
    sid = running(client, auth, ws, camera["id"], ago(5))
    token = auth["Authorization"].split()[1]
    with client.websocket_connect("/ws/live") as br:
        br.send_json({"type": "auth", "token": token})
        st = _until(br, "status")
        assert st["worker"]["connected"] and st["session"]["id"] == sid
        live = {"type": "live_state", "session_id": sid, "people": [{"track": 3, "label": "Person 1",
                                                                      "state": "working", "for_seconds": 12.5}]}
        ws.send_bytes(b"\xff\xd8not asked for\xff\xd9")  # no frames until the browser asks: saves data
        ws.send_json(live)
        assert br.receive_json() == live
        br.send_json({"type": "frames", "on": True})  # the Live page is on screen
        _wait(lambda: all(b.wants_frames for b in hub(client).browsers))
        ws.send_bytes(b"\xff\xd8jpeg\xff\xd9")
        assert br.receive_bytes() == b"\xff\xd8jpeg\xff\xd9"
        br.send_json({"type": "frames", "on": False})  # it left the screen
        _wait(lambda: not any(b.wants_frames for b in hub(client).browsers))
        client.post(f"/api/cameras/{camera['id']}/stop", headers=auth)
        _until(br, "status", lambda m: m["session"] is None)  # the stop reaches the browser
    close(ws)


# -- browser cameras -------------------------------------------------------------------------------------


def hub(client):
    return client.app.state.hub


def token_of(auth: dict) -> str:
    return auth["Authorization"].split()[1]


def _wait(check, timeout: float = 3.0) -> None:
    """Until `check()` is true: for what another socket's message changed in the hub."""
    end = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def jpeg(n: int) -> bytes:
    return b"\xff\xd8" + bytes([n]) * 20 + b"\xff\xd9"


def browser_camera(client, auth, name="Phone", side="back") -> dict:
    r = client.post("/api/cameras", json={"name": name, "source_type": "browser", "source_uri": side}, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()


def camera_link(client, auth, camera_id):
    cl = client.websocket_connect("/ws/camera")
    cl.__enter__()
    _open.append(cl)
    cl.send_json({"type": "auth", "token": token_of(auth), "camera_id": str(camera_id)})
    return cl


def closed_with(ws) -> int:
    with pytest.raises(WebSocketDisconnect) as e:
        ws.receive_text()
    return e.value.code


def test_a_browser_camera_starts_with_the_back_or_front_camera(client, auth):
    assert browser_camera(client, auth, "Phone", "front")["source_uri"] == "front"
    r = client.post("/api/cameras", json={"name": "Odd", "source_type": "browser", "source_uri": "left"}, headers=auth)
    assert r.status_code == 422


def test_a_browser_camera_needs_a_worker_that_can_take_it(client, auth):
    cam = browser_camera(client, auth)
    connect(client)  # an older worker: no "browser" feature
    r = client.post(f"/api/cameras/{cam['id']}/start", headers=auth)
    assert r.status_code == 409 and "too old" in r.json()["detail"]


def test_browser_camera_pictures_reach_the_worker_newest_only(client, auth):
    cam = browser_camera(client, auth)
    ws = connect(client, features=["browser"])
    msg = start(client, auth, ws, cam["id"])
    assert (msg["camera"]["source_type"], msg["camera"]["source_uri"]) == ("browser", "back")
    sid = uuid.UUID(msg["session_id"])
    cl = camera_link(client, auth, cam["id"])
    assert cl.receive_json() == {"type": "ready", "session_id": str(sid)}

    ws.send_json({"type": "next_frame", "session_id": str(sid)})  # asked first: the picture goes when it comes
    _wait(lambda: hub(client).feed_wanted == sid)
    cl.send_bytes(jpeg(1))
    assert ws.receive_bytes() == sid.bytes + jpeg(1)

    for n in (2, 3, 4):  # sent before the worker asks: only the newest is kept
        cl.send_bytes(jpeg(n))
    cl.send_bytes(b"not a picture")  # ignored
    _wait(lambda: hub(client).feed.picture == jpeg(4))
    assert hub(client).feed_wanted is None  # nothing goes to the worker until it asks
    ws.send_json({"type": "next_frame", "session_id": str(sid)})
    assert ws.receive_bytes() == sid.bytes + jpeg(4)
    assert hub(client).feed.picture is None  # each picture goes once

    ws.send_json({"type": "next_frame", "session_id": str(uuid.uuid4())})  # not the running session: ignored
    ws.send_json({"type": "heartbeat", "session_id": str(sid)})
    _wait(lambda: hub(client).active.last_heartbeat_at is not None)
    assert hub(client).feed_wanted is None

    client.post(f"/api/cameras/{cam['id']}/stop", headers=auth)
    assert closed_with(cl) == 4001  # the dashboard stops its camera
    assert hub(client).feed is None


def test_the_camera_link_is_only_for_a_running_browser_camera(client, auth, camera):
    phone = browser_camera(client, auth)
    assert closed_with(camera_link(client, auth, phone["id"])) == 4409  # not running
    ws = connect(client, features=["browser"])
    running(client, auth, ws, camera["id"], ago(1))
    assert closed_with(camera_link(client, auth, camera["id"])) == 4409  # running, but a video file
    with client.websocket_connect("/ws/camera") as cl:
        cl.send_json({"type": "auth", "token": "junk", "camera_id": phone["id"]})
        assert closed_with(cl) == 4401


def test_a_second_device_takes_over_a_browser_camera(client, auth):
    cam = browser_camera(client, auth)
    ws = connect(client, features=["browser"])
    sid = uuid.UUID(start(client, auth, ws, cam["id"])["session_id"])
    first = camera_link(client, auth, cam["id"])
    assert first.receive_json()["type"] == "ready"
    assert client.post(f"/api/cameras/{cam['id']}/start", headers=auth).json()["id"] == str(sid)  # already running
    second = camera_link(client, auth, cam["id"])
    assert second.receive_json()["type"] == "ready"
    assert closed_with(first) == 4000
    second.send_bytes(jpeg(7))
    ws.send_json({"type": "next_frame", "session_id": str(sid)})
    assert ws.receive_bytes() == sid.bytes + jpeg(7)
