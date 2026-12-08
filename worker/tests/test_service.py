"""The worker service's own logic: segment messages, the outbox, the gallery on the wire, the real-speed reader."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np
import pytest

from service.mapper import SegmentMapper, decode_vector, encode_vector, gallery_from_backend, person_message
from service.outbox import Outbox
from service.runner import SpeedStats
from service.source import BrowserSource, RealtimeSource, hide_password, list_videos, resolve_uri
from vision.draw import draw_preview
from vision.faces import Gallery

T0 = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)


def mapper():
    sent = []
    return SegmentMapper("sess-1", T0, sent.append), sent


def secs(iso: str | None) -> float | None:
    return None if iso is None else (datetime.fromisoformat(iso) - T0).total_seconds()


def final(sent) -> dict:
    """The last message per segment id, as the backend ends up storing it."""
    out = {}
    for m in sent:
        out[m["id"]] = (m["person_id"], m["state"], secs(m["started_at"]), secs(m["ended_at"]))
    return out


# -- segments --------------------------------------------------------------------------------------------


def test_state_changes_become_segments():
    m, sent = mapper()
    m.change(1, "working", 0)
    m.change(1, "working", 3)  # same state: nothing new
    m.change(1, "phone", 5)
    m.close_all(10)
    assert [x["type"] for x in sent] == ["segment_opened", "segment_closed", "segment_opened", "segment_closed"]
    assert sorted(final(sent).values(), key=lambda v: v[2]) == [(None, "working", 0, 5), (None, "phone", 5, 10)]
    assert all(x["session_id"] == "sess-1" for x in sent)


def test_unidentified_track_gets_no_away_until_identified():
    m, sent = mapper()
    m.change(1, "working", 0)
    m.change(1, "away", 8)  # removed without a face yet
    assert sorted(final(sent).values()) == [(None, "working", 0, 8)]
    m.identified(1, "P")  # decided as it leaves: the time and the away go to the person
    m.close_all(30)
    assert sorted(final(sent).values(), key=lambda v: v[2]) == [("P", "working", 0, 8), ("P", "away", 8, 30)]


def test_late_identification_moves_all_the_tracks_time():
    m, sent = mapper()
    m.change(1, "idle", 0)
    m.change(1, "working", 4)
    m.identified(1, "P")
    m.close_all(10)
    assert {v[0] for v in final(sent).values()} == {"P"}


def test_returning_person_away_ends_where_the_new_track_began():
    m, sent = mapper()
    m.identified(1, "P")
    m.change(1, "working", 0)
    m.change(1, "away", 10)  # P leaves
    m.first_seen[2] = 20
    m.change(2, "working", 21)  # a new track; not known yet
    m.identified(2, "P")  # it is P again
    m.close_all(40)
    assert sorted(final(sent).values(), key=lambda v: v[2]) == [
        ("P", "working", 0, 10), ("P", "away", 10, 20), ("P", "working", 21, 40)]  # fmt: skip


def test_switch_time_never_goes_before_the_open_segment():
    m, sent = mapper()
    m.change(1, "working", 5)
    m.change(1, "idle", 4)  # a backdated switch earlier than the current start
    m.close_all(9)
    assert sorted(final(sent).values(), key=lambda v: v[2]) == [(None, "working", 5, 5), (None, "idle", 5, 9)]


# -- the outbox ------------------------------------------------------------------------------------------


def test_outbox_keeps_stored_messages_until_acked_and_resends_in_order():
    box = Outbox()
    a = box.add({"n": 1}, stored=True)
    done = []
    box.add({"n": 2}, stored=False, on_sent=lambda: done.append(True))
    c = box.add({"n": 3}, stored=True)
    order = []
    while (item := box.next_unsent()) is not None:
        order.append(item[1]["n"])
        box.mark_sent(item[0])
    assert order == [1, 2, 3] and done == [True] and len(box) == 2  # the control message is gone once sent
    box.ack([a])
    box.reset()  # a reconnect: what is not acked goes again
    assert box.next_unsent()[0] == c and box.next_unsent() is None
    box.nack(c, retry=True)
    assert box.next_unsent()[0] == c
    box.nack(c, retry=False)
    assert len(box) == 0


def test_stored_messages_get_a_msg_id():
    box = Outbox()
    msg = {"type": "segment_opened"}
    key = box.add(msg, stored=True)
    assert msg["msg_id"] == key


# -- the gallery on the wire ------------------------------------------------------------------------------


def test_gallery_round_trip():
    g = Gallery(10)
    rng = np.random.default_rng(0)
    p = g.add_person([rng.standard_normal(128).astype(np.float32) for _ in range(3)], [0.9, 0.5, 0.7],
                     np.zeros((40, 30, 3), np.uint8))  # fmt: skip
    msg = person_message(p, new=True, first_seen_at=T0.isoformat())
    assert msg["type"] == "person_created" and msg["thumbnail"] and len(msg["embeddings"]) == 3
    data = {"next_number": 5, "persons": [{"id": p.id, "label": p.label, "embeddings": msg["embeddings"]},
                                          {"id": "no-faces", "label": "Person 4", "embeddings": []}]}  # fmt: skip
    g2 = gallery_from_backend(data, 10)
    assert g2.next_number == 5 and list(g2.persons) == [p.id]
    for a, b in zip(g2.persons[p.id].embeddings, p.embeddings, strict=True):
        np.testing.assert_array_equal(a, b)
    assert decode_vector(encode_vector(np.ones((1, 128), np.float32))).shape == (128,)
    assert "thumbnail" not in person_message(p, new=False, first_seen_at=T0.isoformat())


# -- the reader -------------------------------------------------------------------------------------------


@pytest.fixture
def clip(tmp_path) -> Path:
    path = tmp_path / "c.avi"
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for i in range(15):  # 1.5 s
        w.write(np.full((48, 64, 3), i * 10, np.uint8))
    w.release()
    return path


def test_reader_plays_at_real_speed_and_ends(clip):
    src = RealtimeSource(str(clip), process_fps=5)
    start = time.monotonic()
    src.start()
    times = []
    while (item := src.read(timeout=2)) is not None or not src.ended:
        if item:
            times.append(item[0])
    elapsed = time.monotonic() - start
    src.stop()
    assert times == sorted(times) and times[0] == 0.0 and len(times) >= 6
    assert 1.2 <= elapsed <= 3.0  # about the clip's 1.5 s, not as fast as it can decode
    assert all(b - a >= 0.19 for a, b in pairwise(times))  # about 5 a second


def test_reader_keeps_the_processing_rate_on_a_25fps_video(tmp_path):
    path = tmp_path / "c25.avi"
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 25, (64, 48))
    for i in range(50):  # 2 s
        w.write(np.full((48, 64, 3), i * 5, np.uint8))
    w.release()
    src = RealtimeSource(str(path), process_fps=10)
    src.start()
    times = []
    while (item := src.read(timeout=2)) is not None or not src.ended:
        if item:
            times.append(round(item[0], 2))
    src.stop()
    # 10 a second, like the offline reader; picking every 3rd frame would give 0, 0.12, 0.24 ... (17 frames)
    assert times[:6] == [0.0, 0.12, 0.2, 0.32, 0.4, 0.52] and len(times) == 20


def test_reader_loops_with_time_counting_up(clip):
    src = RealtimeSource(str(clip), process_fps=5, loop=True)
    src.start()
    last = 0.0
    deadline = time.monotonic() + 2.5
    while time.monotonic() < deadline:
        item = src.read(timeout=1)
        if item:
            assert item[0] >= last
            last = item[0]
    src.stop()
    assert last > 1.5 and not src.error  # went past the end of the clip


def test_list_videos_finds_video_files_in_subfolders(tmp_path):
    for name in ("b.MP4", "desk/a.avi", "notes.txt", ".hidden/x.mp4", "desk/.y.mp4"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"")
    assert list_videos(tmp_path) == ["b.MP4", "desk/a.avi"]
    assert list_videos(tmp_path / "missing") == []
    assert resolve_uri("file", "desk/a.avi", tmp_path) == str(tmp_path / "desk" / "a.avi")


def test_missing_video_and_relative_paths(tmp_path):
    with pytest.raises(OSError):
        RealtimeSource(str(tmp_path / "nope.mp4"), 10)
    assert resolve_uri("file", "a.mp4", tmp_path) == str(tmp_path / "a.mp4")
    assert resolve_uri("file", str(tmp_path / "b.mp4"), "/elsewhere") == str(tmp_path / "b.mp4")
    assert resolve_uri("rtsp", "rtsp://cam/1", tmp_path) == "rtsp://cam/1"


# -- cameras on this computer (live sources) ---------------------------------------------------------------


class FakeCamera:
    """Stands in for cv2.VideoCapture on a camera: `frames` is a function of the frame number,
    returning an image, or None once the camera stops."""

    def __init__(self, frames, fps: float = 30.0) -> None:
        self.frames, self.fps, self.n, self.released = frames, fps, 0, False

    def get(self, prop):
        return self.fps if prop == cv2.CAP_PROP_FPS else 0

    def set(self, prop, value) -> bool:
        return True

    def isOpened(self) -> bool:
        return not self.released

    def grab(self) -> bool:
        time.sleep(1 / self.fps)
        self._img = None if self.released else self.frames(self.n)
        self.n += 1
        return self._img is not None

    def retrieve(self):
        return True, self._img

    def release(self) -> None:
        self.released = True


def noise(n: int) -> np.ndarray:
    return np.random.default_rng(n).integers(0, 255, (48, 64, 3), dtype=np.uint8)  # a new picture every frame


def run_live(src: RealtimeSource, seconds: float) -> int:
    """Read for up to `seconds` or until the source ends; the number of frames handed out."""
    src.start()
    got, deadline = 0, time.monotonic() + seconds
    while time.monotonic() < deadline and not src.ended:
        if src.read(timeout=0.2):
            got += 1
    src.stop()
    return got


def test_live_camera_reads_on_the_clock():
    src = RealtimeSource("cam", 10, live=True, opener=lambda: FakeCamera(noise), label="camera 'Webcam'")
    got = run_live(src, 1.0)
    assert 7 <= got <= 11 and src.error is None  # 10 a second from a 30 fps camera


def test_live_camera_that_stops_is_opened_again():
    opened = []

    def opener():
        # the first camera object dies after 5 frames; the second one works
        cam = FakeCamera((lambda n: noise(n) if n < 5 else None) if not opened else noise)
        opened.append(cam)
        return cam

    src = RealtimeSource("cam", 10, live=True, opener=opener, label="camera 'Webcam'", stall_seconds=2)
    got = run_live(src, 1.5)
    assert len(opened) == 2 and src.error is None and got >= 8


def test_live_camera_gone_for_good_ends_with_an_error():
    calls = []

    def opener():
        calls.append(1)
        if len(calls) > 1:
            raise OSError("camera 'Webcam' is not connected to this computer")
        return FakeCamera(lambda n: noise(n) if n < 3 else None)

    src = RealtimeSource("cam", 10, live=True, opener=opener, label="camera 'Webcam'", stall_seconds=0.6)
    run_live(src, 3)
    assert src.ended and src.error == "camera 'Webcam' stopped sending pictures"


def test_a_still_picture_counts_as_stopped():
    """OBS's Virtual Camera sends a still placeholder while OBS isn't feeding it."""
    still = noise(0)
    src = RealtimeSource("cam", 10, live=True, opener=lambda: FakeCamera(lambda n: still),
                         label="camera 'OBS Virtual Camera'", stall_seconds=0.6)  # fmt: skip
    run_live(src, 3)
    assert src.ended and src.error.startswith("camera 'OBS Virtual Camera' stopped sending pictures (the same picture")
    assert "Start Virtual Camera" in src.error


def test_cameras_are_listed_and_opened_by_name(monkeypatch):
    from types import SimpleNamespace

    import cv2_enumerate_cameras

    from service import source

    cams = [SimpleNamespace(index=0, name="USB Camera"), SimpleNamespace(index=1, name="OBS Virtual Camera"),
            SimpleNamespace(index=2, name="USB Camera")]  # fmt: skip
    monkeypatch.setattr(cv2_enumerate_cameras, "enumerate_cameras", lambda api: cams)
    assert source.list_devices() == ["USB Camera", "OBS Virtual Camera", "USB Camera (2)"]
    opened = []
    monkeypatch.setattr(source.cv2, "VideoCapture", lambda i, api: opened.append(i) or FakeCamera(noise))
    source.open_device("USB Camera (2)")
    assert opened == [2]  # the second camera with that name
    with pytest.raises(OSError, match="not connected to this computer"):
        source.open_device("Iriun Webcam")


def test_rtsp_passwords_stay_out_of_messages():
    assert hide_password("rtsp://admin:secret@10.0.0.5:554/stream") == "rtsp://10.0.0.5:554/stream"
    assert hide_password("rtsp://10.0.0.5/stream") == "rtsp://10.0.0.5/stream"


# -- browser cameras (a phone's camera, through the backend) ----------------------------------------------


def jpeg_of(value: int, w: int = 96, h: int = 54) -> bytes:
    return cv2.imencode(".jpg", np.full((h, w, 3), value, np.uint8))[1].tobytes()


def test_browser_source_asks_for_each_picture_and_keeps_the_newest():
    asks = []
    src = BrowserSource("camera 'Phone'", lambda: asks.append(1))
    src.start()
    assert len(asks) == 1  # asks for the first picture
    for v in (10, 20, 30):  # three arrive before the pipeline is ready: only the newest is kept
        src.push(jpeg_of(v))
    t, frame = src.read(timeout=1)
    assert frame.shape == (54, 96, 3) and abs(int(frame.mean()) - 30) <= 2 and 0 <= t < 1
    assert len(asks) == 2  # taking one asks for the next, which travels while this one is processed
    assert src.read(timeout=0.05) is None  # nothing new yet
    src.push(b"\xff\xd8 broken")
    assert src.read(timeout=1) is None  # a broken picture is skipped
    assert src.frames_read == 1 and src.error is None and not src.ended
    src.stop()
    assert src.read(timeout=1) is None


def test_browser_source_asks_again_when_nothing_comes():
    asks = []
    src = BrowserSource("camera 'Phone'", lambda: asks.append(time.monotonic()), ask_again=0.1)
    src.start()
    assert src.read(timeout=0.35) is None
    assert len(asks) >= 3  # a request lost in a reconnect doesn't stall the camera


def test_browser_source_that_stops_ends_with_an_error():
    src = BrowserSource("camera 'Phone'", lambda: None, stall_seconds=0.2, ask_again=0.05)
    src.start()
    src.push(jpeg_of(50))
    assert src.read(timeout=1) is not None
    deadline = time.monotonic() + 2
    while not src.ended and time.monotonic() < deadline:
        assert src.read(timeout=0.1) is None
    assert src.ended
    assert src.error == "camera 'Phone' stopped sending pictures (keep its page open, with the screen on)"


def test_browser_source_counts_its_pictures_for_the_stats_line():
    src = BrowserSource("camera 'Phone'", lambda: None)
    src.start()
    for v in (10, 20):  # the second arrives before the first is used
        src.push(jpeg_of(v))
    assert src.read(timeout=1) is not None
    text = src.stats_text()
    assert text.startswith("phone pictures: 2 received, 1 replaced by a newer one before use, each arriving ")
    assert text.endswith(" ms after it was asked for (median)")
    assert src.stats_text() == "phone pictures: 0 received, 0 replaced by a newer one before use"  # counts again


def test_speed_stats_line_every_30_seconds():
    stats = SpeedStats(every=30, now=0.0)
    for i in range(60):  # 60 pictures; objects on every 2nd, a preview on every 3rd
        stats.add(50.0, {"body": 40.0, "objects": 30.0, "faces": 2.0, "tracking": 1.0}, i % 2 == 0,
                  6.0 if i % 3 == 0 else None)  # fmt: skip
    assert stats.line(29.9) is None
    assert stats.line(30.0, lambda: "phone pictures: 60 received") == (
        "speed: 2.0 pictures/s | ms per picture: body 40, objects 30 (ran on 30 of 60), faces 2, tracking 1, "
        "preview 6 (ran on 20), waiting for a picture 50 | phone pictures: 60 received"
    )
    assert stats.n == 0 and stats.line(100.0) is None  # counting starts again; nothing to say without pictures


def test_preview_fits_the_longer_side_and_never_enlarges():
    def size(w, h):
        return draw_preview(np.zeros((h, w, 3), np.uint8), [], 640).shape[:2]

    assert size(1920, 1080) == (360, 640)  # landscape: 640 wide, as before
    assert size(540, 960) == (640, 360)  # a phone held upright: 640 tall, not enlarged to 640 wide
    assert size(320, 240) == (240, 320)  # already small: kept


def test_preview_leaves_out_people_out_of_sight():
    from types import SimpleNamespace

    from vision.tracking import kalman

    def view(x, visible):
        mean, _ = kalman.initiate(kalman.xyxy_to_cxcywh(np.array([x, 100, x + 80, 300], np.float32)))
        track = SimpleNamespace(box=kalman.cxcywh_to_xyxy(mean), track_id=1)
        return SimpleNamespace(track=track, status="person", state="working", visible=visible, person=None)

    blank = np.zeros((480, 640, 3), np.uint8)
    assert draw_preview(blank, [view(100, False)], 640).max() == 0  # a lost box: nothing drawn
    assert draw_preview(blank, [view(100, True)], 640).max() > 0
