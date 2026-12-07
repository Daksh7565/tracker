"""One camera session: the pipeline thread (docs/ARCHITECTURE.md section 4).

It plays the source through the reader thread, runs steps 1-4 on the newest frame, and hands
messages to the client (the sender): segments and people to keep, plus live state once a second
and a preview frame about 5 times a second.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import cv2

from vision.draw import draw_preview
from vision.faces import FaceParams, FaceReader, IdentityManager, IdentityParams
from vision.models import YoloDetect, YoloPose
from vision.models.runtime import resolve_backend
from vision.pipeline import Pipeline

from .mapper import SegmentMapper, gallery_from_backend, person_message
from .settings import WORKER_DIR, Settings
from .source import BrowserSource, RealtimeSource, open_device, resolve_uri

log = logging.getLogger("session")


@dataclass
class Models:
    pose: YoloPose
    detect: YoloDetect
    faces: FaceReader | None
    runtime: str
    size: str

    @property
    def device(self) -> str:
        return f"{self.runtime}, yolo11{self.size}" + ("" if self.faces else ", faces off")


def load_models(cfg: dict, settings: Settings) -> Models:
    """Loaded once when the worker starts, and shared by every session (one session at a time)."""
    runtime = resolve_backend(settings.runtime)
    size = settings.model_size if settings.model_size != "auto" else ("m" if runtime == "ort-cuda" else "s")
    weights = WORKER_DIR / "weights"
    mp, md = cfg["models"]["pose"], cfg["models"]["detect"]
    pose = YoloPose(weights / f"yolo11{size}-pose.onnx", runtime, min_confidence=mp["min_confidence"],
                    nms_iou=mp["nms_iou"])  # fmt: skip
    detect = YoloDetect(weights / f"yolo11{size}.onnx", runtime, min_confidence=md["min_confidence"],
                        nms_iou=md["nms_iou"], classes=md.get("classes"))  # fmt: skip
    faces = None
    if settings.faces:
        fc = cfg.get("faces", {})
        faces = FaceReader(weights / fc.get("detector", "face_detection_yunet_2023mar.onnx"),
                           weights / fc.get("recognizer", "face_recognition_sface_2021dec.onnx"),
                           FaceParams.from_dict(fc))  # fmt: skip
    return Models(pose, detect, faces, runtime, size)


class SpeedStats:
    """Where each picture's time goes, written to the worker's log every `every` seconds of a session.

    "waiting for a picture" is the time between finishing one picture and getting the next (for a phone
    camera this includes the trip through the backend). Objects and preview don't run on every picture,
    so their times are averaged over the pictures they ran on.
    """

    STEPS = ("wait", "body", "objects", "faces", "tracking", "preview")

    def __init__(self, every: float = 30.0, now: float | None = None) -> None:
        self.every = every
        self._reset(time.monotonic() if now is None else now)

    def _reset(self, now: float) -> None:
        self.since, self.n, self.n_objects, self.n_preview = now, 0, 0, 0
        self.total = dict.fromkeys(self.STEPS, 0.0)

    def add(self, wait_ms: float, ms: dict[str, float], ran_objects: bool, preview_ms: float | None) -> None:
        self.n += 1
        self.total["wait"] += wait_ms
        for k in ("body", "faces", "tracking"):
            self.total[k] += ms.get(k, 0.0)
        if ran_objects:
            self.n_objects += 1
            self.total["objects"] += ms.get("objects", 0.0)
        if preview_ms is not None:
            self.n_preview += 1
            self.total["preview"] += preview_ms

    def line(self, now: float, extra: Callable[[], str] | None = None) -> str | None:
        """The stats line once `every` seconds have passed, then counting starts again; else None."""
        span = now - self.since
        if span < self.every or self.n == 0:
            return None
        t, n = self.total, self.n
        text = (f"speed: {n / span:.1f} pictures/s | ms per picture: body {t['body'] / n:.0f}, "
                f"objects {t['objects'] / max(self.n_objects, 1):.0f} (ran on {self.n_objects} of {n}), "
                f"faces {t['faces'] / n:.0f}, tracking {t['tracking'] / n:.0f}, "
                f"preview {t['preview'] / max(self.n_preview, 1):.0f} (ran on {self.n_preview}), "
                f"waiting for a picture {t['wait'] / n:.0f}")  # fmt: skip
        if extra is not None:
            text += f" | {extra()}"
        self._reset(now)
        return text


class SessionRunner(threading.Thread):
    def __init__(self, cmd: dict, settings: Settings, cfg: dict, models: Models, sink) -> None:
        """`sink`: the client. stored(msg), control(msg, ends_session), live(msg), frame(jpeg), finished(runner),
        want_frame(session_id) (a browser camera: ask the backend for the next picture)."""
        super().__init__(name="pipeline", daemon=True)
        self.cmd, self.settings, self.cfg, self.models, self.sink = cmd, settings, cfg, models, sink
        self.session_id: str = cmd["session_id"]
        self.source: RealtimeSource | BrowserSource | None = None
        self._stop_requested = threading.Event()
        self._frame_times: deque[float] = deque(maxlen=50)
        pc = cfg.get("pipeline", {})
        self.process_fps = float(pc.get("process_fps", 10))
        self.preview_every = 1.0 / float(pc.get("preview_fps", 5))
        self.preview_width = int(pc.get("preview_width_px", 640))

    @property
    def fps(self) -> float | None:
        ft = self._frame_times
        return round((len(ft) - 1) / (ft[-1] - ft[0]), 1) if len(ft) > 1 and ft[-1] > ft[0] else None

    def request_stop(self) -> None:
        self._stop_requested.set()

    def feed(self, jpeg: bytes) -> None:
        """A browser camera's picture, from the backend."""
        if isinstance(self.source, BrowserSource):
            self.source.push(jpeg)

    def run(self) -> None:
        try:
            self._run()
        except Exception as e:
            log.exception("session %s crashed", self.session_id)
            self.sink.control({"type": "error", "session_id": self.session_id, "message": f"worker error: {e}"}, True)
        finally:
            self.sink.finished(self)

    def _error(self, message: str) -> None:
        log.error("session %s: %s", self.session_id, message)
        self.sink.control({"type": "error", "session_id": self.session_id, "message": message}, True)

    def _run(self) -> None:
        cam, opts = self.cmd["camera"], self.cmd.get("settings") or {}
        kind = cam["source_type"]
        uri = resolve_uri(kind, cam["source_uri"], self.settings.video_dir)
        try:
            if kind == "device":  # a camera on this computer, by name
                source = RealtimeSource(uri, self.process_fps, live=True, label=f"camera {uri!r}",
                                        opener=lambda: open_device(uri))  # fmt: skip
            elif kind == "browser":  # a phone's camera, sent by its dashboard through the backend
                source = BrowserSource(f"camera {cam['name']!r}", lambda: self.sink.want_frame(self.session_id))
            else:
                source = RealtimeSource(uri, self.process_fps, live=kind == "rtsp", loop=bool(opts.get("loop")))
        except OSError as e:
            self._error(str(e))
            return
        self.source = source
        fc = self.cfg.get("faces", {})
        gallery = gallery_from_backend(self.cmd.get("gallery") or {}, int(fc.get("gallery_max_per_person", 10)))
        identity = None
        if self.models.faces:
            identity = IdentityManager(self.models.faces, gallery, IdentityParams.from_dict(fc))
        pipe = Pipeline(self.cfg, self.models.pose, self.models.detect, identity)
        t0 = datetime.now(UTC)
        source.start()
        self.sink.control({"type": "started", "session_id": self.session_id, "started_at": t0.isoformat()}, False)
        mapper = SegmentMapper(self.session_id, t0, self.sink.stored)
        log.info("session %s: playing %s (%s people known)", self.session_id, source.label, len(gallery))

        t_last, last_live, last_preview = 0.0, float("-inf"), float("-inf")
        last_item, stalled = time.monotonic(), None
        stats, waiting_since = SpeedStats(), time.perf_counter()
        source_stats = getattr(source, "stats_text", None)  # a phone camera's pictures
        try:
            while not self._stop_requested.is_set():
                item = source.read(timeout=1.0)
                if item is None:
                    if source.ended:
                        break
                    # A backstop for a camera driver that hangs instead of failing.
                    if source.live and time.monotonic() - last_item > source.stall_seconds + 5:
                        stalled = f"{source.label} stopped sending pictures"
                        break
                    continue
                last_item = time.monotonic()
                wait_ms = 1000 * (time.perf_counter() - waiting_since)
                t, frame = item
                r = pipe.process(t, frame)
                t_last = t
                for v in r.people:
                    mapper.first_seen.setdefault(v.track.track_id, v.track.first_seen)
                for tid, state, since in r.changes:
                    mapper.change(tid, state, since)
                for d in r.identified:
                    self._identified(d, mapper, gallery)
                now = time.monotonic()
                self._frame_times.append(now)
                if now - last_live >= 1.0:
                    last_live = now
                    self.sink.live(self._live_state(t, r.people, mapper, identity))
                preview_ms = None
                if now - last_preview >= self.preview_every:
                    last_preview = now
                    p0 = time.perf_counter()
                    small = draw_preview(frame, r.people, self.preview_width)
                    ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 70])
                    preview_ms = 1000 * (time.perf_counter() - p0)
                    if ok:
                        self.sink.frame(buf.tobytes())
                stats.add(wait_ms, r.ms, r.ran_detect, preview_ms)
                line = stats.line(now, source_stats)
                if line:
                    log.info("session %s: %s", self.session_id[:8], line)
                waiting_since = time.perf_counter()
        finally:
            source.stop()

        before = len(identity.decisions) if identity else 0
        pipe.finish(t_last)  # decides tracks that still have faces but no identity
        for d in identity.decisions[before:] if identity else []:
            self._identified(d, mapper, gallery)
        mapper.close_all(t_last)
        if self._stop_requested.is_set():
            log.info("session %s: stopped at video time %.1f s", self.session_id, t_last)
        elif stalled or source.error:
            self._error(stalled or (source.error if source.live else f"reading {source.label} failed: {source.error}"))
        else:
            log.info("session %s: video ended at %.1f s", self.session_id, t_last)
            self.sink.control({"type": "video_ended", "session_id": self.session_id, "at": mapper.at(t_last)}, True)

    def _identified(self, d, mapper: SegmentMapper, gallery) -> None:
        """The person first (the backend needs them before their segments), then the track's time."""
        p = gallery.persons[d.person_id]
        first = mapper.first_seen.get(d.track_id, d.t)
        self.sink.stored(person_message(p, d.new, mapper.at(first)))
        mapper.identified(d.track_id, d.person_id)
        log.info("ID %d -> %s (%s, cosine %.2f)", d.track_id, d.label, "new" if d.new else "matched", d.score)

    def _live_state(self, t: float, views, mapper: SegmentMapper, identity) -> dict:
        people = []
        for v in views:
            if v.status == "ghost":
                continue
            tid = v.track.track_id
            seg = mapper.open_segment(tid)
            people.append({
                "track": tid, "person_id": identity.owner.get(tid) if identity else None, "label": v.person,
                "state": v.state, "status": v.status, "visible": v.visible,
                "since": mapper.at(seg.start) if seg else None, "seconds": round(t - seg.start, 1) if seg else None,
            })  # fmt: skip
        return {"type": "live_state", "session_id": self.session_id, "t": mapper.at(t), "fps": self.fps,
                "people": people}  # fmt: skip
