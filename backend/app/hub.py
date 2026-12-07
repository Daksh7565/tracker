"""The WebSocket hub: one worker, any number of browsers, and the running session.

- The worker connects OUT to /ws/worker with the worker token. Its first message must be `hello`.
  A newer worker connection replaces an older one; the older is closed with code 4000 and stops.
- Browsers connect to /ws/live and send {"type": "auth", "token": <login token>} first. They then get
  `status` messages and the worker's `live_state` messages as sent. Preview JPEGs (binary frames) go
  only to a browser that asked with {"type": "frames", "on": true}: the dashboard does so while its
  Live page is on screen, to save data. A slow browser only ever misses preview frames, never status.
- A browser camera (source type "browser"): the dashboard that pressed Start connects to /ws/camera
  with {"type": "auth", "token": ..., "camera_id": ...} and sends JPEG pictures as binary frames. Only
  the newest is kept. The worker asks for one with `next_frame` when it is ready, and gets it as a
  binary frame: the session's 16-byte UUID, then the JPEG. So the worker is sent no more pictures than
  it uses. A newer camera connection replaces an older one (code 4000); the camera link is closed with
  code 4001 when the session ends, and refused with 4409 when that camera isn't running.
- One camera at a time: start/stop/switch run one at a time under `control`.
- No heartbeat for `heartbeat_timeout_seconds`: the session ends as `worker_lost` at the last heartbeat.
- Live messages (live_state, preview frames, heartbeats) are relayed at once. Everything that touches
  the database goes through ONE saver queue, in arrival order, saved in batches: a slow database never
  delays the live view, and an old and a new connection can never write the same row at once.
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from starlette.concurrency import run_in_threadpool

from . import store
from .config import Settings
from .models import User, utcnow
from .schemas import KnownCameras, SessionOut, StatusOut, WorkerMsg, WorkerOut
from .security import read_token, same_secret

log = logging.getLogger("hub")
_worker_msg = TypeAdapter(WorkerMsg)
HELLO_TIMEOUT = 10.0
AUTH_TIMEOUT = 10.0
MAX_PICTURE_BYTES = 2_000_000  # a browser camera's picture; 960 px JPEGs are about 40-100 KB
HEARTBEAT_DB_EVERY = timedelta(seconds=15)  # the database copy only matters after a backend restart
MAX_BATCH = 200
STORED = ("person_created", "person_updated", "segment_opened", "segment_closed")


class HubError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code, self.detail = status_code, detail


@dataclass
class _Active(store.ActiveSession):
    camera_name: str = ""
    source_type: str = ""


class _Browser:
    """Status and live-state messages queue up (bounded); preview frames: only the newest is kept."""

    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.texts: collections.deque[str] = collections.deque(maxlen=200)
        self.frame: bytes | None = None
        self.wants_frames = False  # set by the dashboard while its Live page is on screen
        self.wake = asyncio.Event()

    def send_text(self, text: str) -> None:
        self.texts.append(text)
        self.wake.set()

    def send_frame(self, data: bytes) -> None:
        self.frame = data
        self.wake.set()

    async def pump(self) -> None:
        with contextlib.suppress(Exception):
            while True:
                await self.wake.wait()
                self.wake.clear()
                while self.texts:
                    await self.ws.send_text(self.texts.popleft())
                if self.frame is not None:
                    frame, self.frame = self.frame, None
                    await self.ws.send_bytes(frame)


@dataclass
class _Feed:
    """The browser sending a browser camera's pictures, and the newest picture not yet sent on."""

    ws: WebSocket
    session_id: uuid.UUID
    picture: bytes | None = None


def _info(hello) -> dict:
    return {"worker_id": hello.worker_id, "version": hello.version, "device": hello.device, "videos": hello.videos,
            "devices": hello.devices}  # fmt: skip


def _short(e: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors()[:5])[:500]


class Hub:
    def __init__(self, sm: sessionmaker, settings: Settings) -> None:
        self.sm = sm
        self.settings = settings
        self.active: _Active | None = None
        self.worker: WebSocket | None = None
        self.worker_info: dict = {}
        self.worker_connected_at: datetime | None = None
        self.worker_last_heartbeat: datetime | None = None
        self.worker_stats: dict = {}
        self.worker_features: set[str] = set()  # what the worker can do beyond the basics, e.g. "browser"
        self.feed: _Feed | None = None  # the browser camera's sender, while one is connected
        self.feed_wanted: uuid.UUID | None = None  # the session the worker wants its next picture for
        # The latest non-empty camera list any worker reported, so the Cameras page can still offer it
        # while no worker is connected. A worker without cameras (Colab) doesn't replace it.
        self.last_devices: KnownCameras | None = None
        self.browsers: set[_Browser] = set()
        self.control = asyncio.Lock()
        self._send_lock = asyncio.Lock()
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=10_000)  # (ws, message, received_at)
        self._saver_task: asyncio.Task | None = None
        self._heartbeat_saved_at: datetime | None = None

    # -- helpers ---------------------------------------------------------------------------------------

    async def db(self, fn, *args):
        """Run fn(db, *args) in a thread, in one transaction (committed if it returns)."""

        def run():
            with self.sm.begin() as db:
                return fn(db, *args)

        return await run_in_threadpool(run)

    async def load(self) -> None:
        """On startup: pick up a session that was running when the backend stopped."""

        def find(db):
            a = store.find_active(db)
            if a is None:
                return None
            cam = store.get_camera(db, a.camera_id)
            return _Active(**vars(a), camera_name=cam.name, source_type=cam.source_type)

        self.active = await self.db(find)
        self._saver_task = asyncio.create_task(self._saver())

    async def close(self) -> None:
        if self._saver_task:
            self._saver_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._saver_task

    async def send_to(self, ws: WebSocket | None, msg: dict) -> bool:
        if ws is None:
            return False
        try:
            async with self._send_lock:
                await ws.send_text(json.dumps(msg, default=str))
            return True
        except Exception:  # the connection is gone; the reader loop cleans up
            return False

    async def send_worker(self, msg: dict) -> bool:
        return await self.send_to(self.worker, msg)

    # -- status ----------------------------------------------------------------------------------------

    def status(self) -> StatusOut:
        a = self.active
        session = (
            SessionOut(id=a.id, camera_id=a.camera_id, camera_name=a.camera_name, status=a.status,
                       started_at=a.started_at, ended_at=None, end_reason=None,
                       last_heartbeat_at=a.last_heartbeat_at, error=None, worker_id=a.worker_id,
                       worker_device=a.worker_device)
            if a else None
        )  # fmt: skip
        if self.worker is None:
            worker = WorkerOut(connected=False)
        else:
            worker = WorkerOut(connected=True, **self.worker_info, connected_at=self.worker_connected_at,
                               last_heartbeat_at=self.worker_last_heartbeat, **self.worker_stats)  # fmt: skip
        return StatusOut(worker=worker, session=session, last_devices=self.last_devices if self.worker is None else None)

    def _remember_devices(self) -> None:
        wid, devices = self.worker_info.get("worker_id"), self.worker_info.get("devices") or []
        if wid and devices:
            self.last_devices = KnownCameras(worker_id=wid, devices=list(devices), at=utcnow())

    def broadcast_text(self, text: str) -> None:
        for b in list(self.browsers):
            b.send_text(text)

    def broadcast_status(self) -> None:
        if self.browsers:
            self.broadcast_text(json.dumps({"type": "status", **self.status().model_dump(mode="json")}))

    # -- camera control -------------------------------------------------------------------------------

    async def start_camera(self, camera_id: uuid.UUID, loop: bool = False) -> SessionOut:
        async with self.control:
            if self.worker is None:
                raise HubError(409, "No worker is connected. Start the worker (Colab or laptop) first.")
            cam = await self.db(store.get_camera, camera_id)
            if cam is None:
                raise HubError(404, "Camera not found")
            if not cam.is_active:
                raise HubError(409, "This camera was removed")
            if cam.source_type == "browser" and "browser" not in self.worker_features:
                raise HubError(409, "The connected worker is too old for browser cameras. Update it (git pull) "
                                    "and start it again.")  # fmt: skip
            now = utcnow()
            if self.active is not None:
                if self.active.camera_id == camera_id:  # already running: nothing to do
                    return await self.db(store.get_session, self.active.id)
                await self._end_active("switched", now)

            wid, wdev = self.worker_info.get("worker_id"), self.worker_info.get("device") or None

            def create(db):
                return store.create_session(db, camera_id, now, wid, wdev), store.gallery(db)

            sess, gallery = await self.db(create)
            self.active = _Active(sess.id, camera_id, "starting", sess.started_at, None, wid, wdev, camera_name=cam.name,
                                  source_type=cam.source_type)  # fmt: skip
            sent = await self.send_worker({
                "type": "start",
                "session_id": str(sess.id),
                "camera": {"id": str(cam.id), "name": cam.name, "source_type": cam.source_type,
                           "source_uri": cam.source_uri},
                "settings": {"loop": loop},
                "gallery": gallery,
            })  # fmt: skip
            if not sent:
                await self._end_active("worker_lost", now, notify=False)
                raise HubError(409, "The worker disconnected before the camera could start. Try again.")
            self.broadcast_status()
            log.info("session %s started on camera %s", sess.id, cam.name)
            return sess

    async def stop_camera(self, camera_id: uuid.UUID) -> SessionOut:
        async with self.control:
            if self.active is None or self.active.camera_id != camera_id:
                raise HubError(409, "This camera is not running")
            return await self._end_active("stopped", utcnow())

    async def _end_active(self, reason: str, at: datetime, notify: bool = True, error: str | None = None) -> SessionOut:
        """Caller holds `control`."""
        a = self.active
        out = await self.db(store.end_session, a.id, reason, at, error)
        self.active = None
        self.feed_wanted = None
        feed = self.feed
        if feed is not None and feed.session_id == a.id:
            self.feed = None
            with contextlib.suppress(Exception):
                await feed.ws.close(code=4001, reason="the camera stopped")
        if notify:
            await self.send_worker({"type": "stop", "session_id": str(a.id), "reason": reason})
        self.broadcast_status()
        log.info("session %s ended: %s", a.id, reason)
        return out

    async def check_worker_lost(self, now: datetime) -> None:
        a = self.active
        if a is None:
            return
        last = a.last_heartbeat_at or a.started_at
        if now - last > timedelta(seconds=self.settings.heartbeat_timeout_seconds):
            async with self.control:
                if self.active is a:
                    await self._end_active("worker_lost", last)

    async def watchdog(self, every: float = 5.0) -> None:
        while True:
            await asyncio.sleep(every)
            try:
                await self.check_worker_lost(utcnow())
            except Exception:
                log.exception("heartbeat check failed")

    # -- the worker connection ------------------------------------------------------------------------

    async def run_worker(self, ws: WebSocket) -> None:
        auth = ws.headers.get("authorization", "")
        token = auth[7:] if auth.lower().startswith("bearer ") else None
        if not same_secret(token, self.settings.worker_token):
            await ws.close(code=1008)  # before accept: the client sees HTTP 403
            return
        await ws.accept()
        try:
            first = json.loads(await asyncio.wait_for(ws.receive_text(), HELLO_TIMEOUT))
            hello = _worker_msg.validate_python(first)
            if hello.type != "hello":
                raise ValueError("the first message must be hello")
        except (TimeoutError, WebSocketDisconnect, ValueError, ValidationError, KeyError):
            with contextlib.suppress(Exception):
                await ws.close(code=4400, reason="send hello first")
            return

        old, self.worker = self.worker, ws
        self.worker_info, self.worker_features, self.feed_wanted = _info(hello), set(hello.features), None
        self._remember_devices()
        self.worker_connected_at, self.worker_last_heartbeat, self.worker_stats = utcnow(), None, {}
        if old is not None:
            with contextlib.suppress(Exception):
                await old.close(code=4000, reason=f"replaced by worker {hello.worker_id[:60]}")
        log.info("worker %s connected (%s)", hello.worker_id, hello.device)
        await self._on_hello(ws, hello)

        try:
            while True:
                msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    if self.active is not None and self.worker is ws:
                        for b in list(self.browsers):
                            if b.wants_frames:
                                b.send_frame(msg["bytes"])
                elif msg.get("text") is not None:
                    await self._on_text(ws, msg["text"])
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            if self.worker is ws:
                self._remember_devices()  # its cameras were there until now
                self.worker, self.feed_wanted = None, None
                log.info("worker disconnected")
                self.broadcast_status()

    async def _on_hello(self, ws: WebSocket, m) -> None:
        a = self.active
        if m.session_id is not None:
            if a is None or a.id != m.session_id:  # that session is over: stop and wait for a new start
                await self.send_to(ws, {"type": "stop", "session_id": str(m.session_id), "reason": "ended"})
            else:  # resumed: that is a sign of life too
                self.worker_last_heartbeat = a.last_heartbeat_at = utcnow()
        elif a is not None:  # we think a session is running but the worker has none: it restarted
            async with self.control:
                if self.active is a:
                    await self._end_active("worker_lost", a.last_heartbeat_at or a.started_at, notify=False)
        self.broadcast_status()

    async def _on_text(self, ws: WebSocket, text: str) -> None:
        try:
            data = json.loads(text)
        except ValueError:
            await self.send_to(ws, {"type": "nack", "msg_id": None, "error": "not JSON"})
            return
        try:
            m = _worker_msg.validate_python(data)
        except ValidationError as e:
            msg_id = data.get("msg_id") if isinstance(data, dict) else None
            await self.send_to(ws, {"type": "nack", "msg_id": msg_id, "error": _short(e)})
            return

        if m.type == "hello":
            self.worker_info, self.worker_features = _info(m), set(m.features)
            self._remember_devices()
            await self._on_hello(ws, m)
        elif m.type in ("videos", "devices"):
            if self.worker is ws:
                self.worker_info[m.type] = getattr(m, m.type)
                self._remember_devices()
                self.broadcast_status()
        elif m.type == "live_state":
            if self.active is not None and m.session_id == self.active.id:
                self.broadcast_text(text)
        elif m.type == "heartbeat":
            await self._on_heartbeat(ws, m)
        elif m.type == "next_frame":
            if self.worker is ws and self.active is not None and m.session_id == self.active.id:
                self.feed_wanted = m.session_id
                await self._send_feed()
        else:  # stored messages, started, video_ended, error: in order, through the saver
            await self._queue.put((ws, m, utcnow()))

    async def _on_heartbeat(self, ws: WebSocket, m) -> None:
        now = utcnow()
        self.worker_last_heartbeat = now
        self.worker_stats = {k: v for k, v in (("fps", m.fps), ("queue", m.queue)) if v is not None}
        a = self.active
        if a is not None and m.session_id == a.id:
            a.last_heartbeat_at = now
            if self._heartbeat_saved_at is None or now - self._heartbeat_saved_at >= HEARTBEAT_DB_EVERY:
                self._heartbeat_saved_at = now
                await self._queue.put((ws, m, now))
        self.broadcast_status()

    # -- the saver: everything that writes worker data, one at a time, in order ------------------------

    async def _saver(self) -> None:
        while True:
            items = [await self._queue.get()]
            while len(items) < MAX_BATCH:
                try:
                    items.append(self._queue.get_nowait())
                except asyncio.QueueEmpty:
                    break
            run: list = []
            for item in items:
                if item[1].type in STORED:
                    run.append(item)
                    continue
                if run:
                    await self._save_run(run)
                    run = []
                try:
                    await self._control(*item)
                except Exception:
                    log.exception("could not handle %s", item[1].type)
            if run:
                await self._save_run(run)

    async def _save_run(self, run: list) -> None:
        try:
            errors = await self.db(store.save_batch, [m for _, m, _ in run])
        except IntegrityError:
            if len(run) > 1:  # find the culprit: one at a time
                for item in run:
                    await self._save_run([item])
                return
            errors = ["conflicts with stored data"]
        except SQLAlchemyError:
            log.exception("could not save %d messages", len(run))
            for ws, m, _ in run:
                await self.send_to(ws, {"type": "nack", "msg_id": m.msg_id, "error": "database unavailable",
                                        "retry": True})  # fmt: skip
            return
        acks: dict[WebSocket, list[str]] = {}
        for (ws, m, _), err in zip(run, errors, strict=True):
            if err is None:
                acks.setdefault(ws, []).append(m.msg_id)
            else:
                log.warning("%s %s refused: %s", m.type, m.msg_id, err)
                await self.send_to(ws, {"type": "nack", "msg_id": m.msg_id, "error": err})
        for ws, ids in acks.items():
            await self.send_to(ws, {"type": "ack", "msg_ids": ids})

    async def _control(self, ws: WebSocket, m, at: datetime) -> None:
        if m.type == "heartbeat":
            await self.db(store.record_heartbeat, m.session_id, at)
        elif m.type == "started":
            await self._on_started(ws, m, at)
        elif m.type == "video_ended":
            await self._end_if_active(m.session_id, "video_ended", m.at or at)
        elif m.type == "error":
            log.warning("worker error: %s", m.message)
            if m.session_id is not None:
                await self._end_if_active(m.session_id, "error", at, error=m.message)

    async def _on_started(self, ws: WebSocket, m, at: datetime) -> None:
        a = self.active
        if a is None or a.id != m.session_id:
            await self.send_to(ws, {"type": "stop", "session_id": str(m.session_id), "reason": "ended"})
            return
        beat = max(a.last_heartbeat_at or at, at)  # a sign of life; never moves backwards
        if await self.db(store.mark_started, a.id, m.started_at, beat):
            a.status, a.started_at, a.last_heartbeat_at = "running", m.started_at, beat
            self.broadcast_status()

    async def _end_if_active(self, session_id: uuid.UUID, reason: str, at: datetime, error: str | None = None) -> None:
        async with self.control:
            if self.active is not None and self.active.id == session_id:
                await self._end_active(reason, at, notify=False, error=error)

    # -- browsers -------------------------------------------------------------------------------------

    async def run_browser(self, ws: WebSocket) -> None:
        await ws.accept()
        if await self._login(ws) is None:
            with contextlib.suppress(Exception):
                await ws.close(code=4401, reason="log in first")
            return

        b = _Browser(ws)
        self.browsers.add(b)
        b.send_text(json.dumps({"type": "status", **self.status().model_dump(mode="json")}))
        pump = asyncio.create_task(b.pump())
        try:
            while True:  # browsers mostly listen; they only say whether they want preview frames
                msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                with contextlib.suppress(ValueError, TypeError, AttributeError):
                    m = json.loads(msg.get("text") or "null")
                    if m.get("type") == "frames":
                        b.wants_frames = m.get("on") is True
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            self.browsers.discard(b)
            pump.cancel()

    async def _login(self, ws: WebSocket) -> dict | None:
        """The first message, if it carries a valid login token for an existing user."""
        try:
            first = await asyncio.wait_for(ws.receive_json(), AUTH_TIMEOUT)
            token = first.get("token") if isinstance(first, dict) and first.get("type") == "auth" else None
            uid = read_token(token or "", self.settings.jwt_secret)
            if uid is not None and await self.db(lambda db: db.get(User, uid) is not None):
                return first
        except (TimeoutError, WebSocketDisconnect, ValueError):
            pass
        return None

    # -- browser cameras ------------------------------------------------------------------------------

    async def run_camera(self, ws: WebSocket) -> None:
        await ws.accept()
        first = await self._login(ws)
        if first is None:
            with contextlib.suppress(Exception):
                await ws.close(code=4401, reason="log in first")
            return
        a = self.active
        if a is None or a.source_type != "browser" or str(a.camera_id) != str(first.get("camera_id")):
            with contextlib.suppress(Exception):
                await ws.close(code=4409, reason="this camera is not running")
            return

        old, feed = self.feed, _Feed(ws, a.id)
        self.feed = feed
        if old is not None:
            with contextlib.suppress(Exception):
                await old.ws.close(code=4000, reason="another device took over this camera")
        log.info("browser camera connected for session %s", a.id)
        try:
            await ws.send_json({"type": "ready", "session_id": str(a.id)})
            while True:
                msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                pic = msg.get("bytes")
                if pic and self.feed is feed and len(pic) <= MAX_PICTURE_BYTES and pic[:2] == b"\xff\xd8":
                    feed.picture = pic  # only the newest is kept
                    await self._send_feed()
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            if self.feed is feed:
                self.feed = None
                log.info("browser camera disconnected")

    async def _send_feed(self) -> None:
        """Send the worker the newest picture, if it has asked for one and there is one it hasn't had."""
        feed, a, worker = self.feed, self.active, self.worker
        if feed is None or feed.picture is None or a is None or worker is None:
            return
        if self.feed_wanted != a.id or feed.session_id != a.id:
            return
        pic, feed.picture, self.feed_wanted = feed.picture, None, None
        with contextlib.suppress(Exception):  # the worker is gone: its reader loop cleans up
            async with self._send_lock:
                await worker.send_bytes(a.id.bytes + pic)
