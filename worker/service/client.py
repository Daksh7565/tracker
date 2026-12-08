"""The connection to the backend: connects out, keeps reconnecting, and runs what the backend asks for.

Threads: this asyncio loop (connection + sender), the session's pipeline thread, its reader thread.
The pipeline thread hands messages over with the thread-safe methods below.

- `hello` first, with the session still running (if any), so a reconnect resumes it.
- Heartbeats every 5 s, with the session, the processing rate and the outbox size.
- Lost connection: retry after 1, 2, 4 ... up to 30 s. Stored messages wait in the outbox and are
  re-sent in order; live state and preview frames made while offline are dropped.
- `start` stops any running session first (a switch); `stop` ends the session the backend names.
- The video files in VIDEO_DIR and the cameras plugged into this computer go with `hello`, and again
  (`videos`, `devices`) whenever they change, checked every 30 s, so the Cameras page can offer them.
- Replaced by a newer worker (close code 4000): this one stops instead of reconnecting, or the two
  would keep knocking each other off.
- A browser camera (a phone's camera, sent by its dashboard): the session asks for each picture with
  `next_frame`, and the backend sends it as a binary frame, the session's 16-byte UUID then the JPEG.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections import deque

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException

from .outbox import Outbox
from .runner import Models, SessionRunner
from .settings import Settings
from .source import list_devices, list_videos

log = logging.getLogger("client")
VERSION = "0.9.2"
FEATURES = ["browser"]  # what this worker can do beyond the basics; the backend checks before starting
RETRY_SECONDS = 5.0  # a message the backend could not save yet ("retry") goes again after this
SOURCE_SCAN_SECONDS = 30.0
REPLACED = 4000  # the backend's close code: a newer worker connection took over


class WorkerClient:
    def __init__(self, settings: Settings, cfg: dict, models: Models) -> None:
        self.settings, self.cfg, self.models = settings, cfg, models
        conn = cfg.get("connection", {})
        self.heartbeat_every = float(conn.get("heartbeat_seconds", 5))
        self.max_wait = float(conn.get("reconnect_max_wait_seconds", 30))
        self.outbox = Outbox()
        self.live_msgs: deque[dict] = deque(maxlen=20)
        self.preview: bytes | None = None
        self.runner: SessionRunner | None = None
        self.session_id: str | None = None  # what we tell the backend we are running
        self.connected = False
        self.videos: list[str] = []
        self.devices: list[str] = []
        self.replaced_by: str | None = None  # set when a newer worker took over: this one has stopped
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self._control = asyncio.Lock()
        self._stopping = False

    # -- called from the pipeline thread ------------------------------------------------------------------

    def stored(self, msg: dict) -> None:
        self._loop.call_soon_threadsafe(self._add, msg, True, None)

    def control(self, msg: dict, ends_session: bool) -> None:
        sid = msg.get("session_id")
        on_sent = (lambda: self._session_over(sid)) if ends_session else None
        self._loop.call_soon_threadsafe(self._add, msg, False, on_sent)

    def live(self, msg: dict) -> None:
        self._loop.call_soon_threadsafe(self._live, msg)

    def frame(self, jpeg: bytes) -> None:
        self._loop.call_soon_threadsafe(self._frame, jpeg)

    def finished(self, runner: SessionRunner) -> None:
        self._loop.call_soon_threadsafe(self._runner_done, runner)

    def want_frame(self, session_id: str) -> None:
        """A browser camera is ready for its next picture (dropped while offline: the source asks again)."""
        self._loop.call_soon_threadsafe(self._live, {"type": "next_frame", "session_id": session_id})

    # -- loop side -----------------------------------------------------------------------------------------

    def _add(self, msg: dict, stored: bool, on_sent) -> None:
        self.outbox.add(msg, stored, on_sent)
        self._wake.set()

    def _live(self, msg: dict) -> None:
        if self.connected:
            self.live_msgs.append(msg)
            self._wake.set()

    def _frame(self, jpeg: bytes) -> None:
        if self.connected:
            self.preview = jpeg
            self._wake.set()

    def _runner_done(self, runner: SessionRunner) -> None:
        if self.runner is runner:
            self.runner = None

    def _session_over(self, session_id: str | None) -> None:
        """The backend now knows the session ended (video_ended / error was written)."""
        if self.session_id == session_id:
            self.session_id = None

    def _hello(self) -> dict:
        return {"type": "hello", "worker_id": self.settings.worker_id, "version": VERSION,
                "device": self.models.device, "session_id": self.session_id, "videos": self.videos,
                "devices": self.devices, "features": FEATURES}  # fmt: skip

    async def _scan_videos(self) -> bool:
        """Look at VIDEO_DIR again (in a thread: on Colab it is Google Drive). True if the list changed."""
        try:
            videos = await asyncio.to_thread(list_videos, self.settings.video_dir)
        except OSError as e:
            log.warning("could not list %s: %s", self.settings.video_dir, e)
            return False
        changed, self.videos = videos != self.videos, videos
        return changed

    async def _scan_devices(self) -> bool:
        """List the cameras plugged into this computer again. True if the list changed."""
        try:
            devices = await asyncio.to_thread(list_devices)
        except Exception as e:  # noqa: BLE001 (a camera driver error must not take the worker down)
            log.warning("could not list cameras: %s", e)
            return False
        changed, self.devices = devices != self.devices, devices
        return changed

    # -- commands ------------------------------------------------------------------------------------------

    async def _stop_runner(self) -> None:
        r = self.runner
        if r is not None:
            r.request_stop()
            await asyncio.to_thread(r.join)
            self.runner = None

    async def _on_start(self, m: dict) -> None:
        async with self._control:
            if self.runner is not None:  # switching cameras
                await self._stop_runner()
            self.session_id = m["session_id"]
            cam = m.get("camera", {})
            log.info("start: session %s, camera %r (%s)", self.session_id, cam.get("name"), cam.get("source_uri"))
            self.runner = SessionRunner(m, self.settings, self.cfg, self.models, self)
            self.runner.start()

    async def _on_stop(self, m: dict) -> None:
        async with self._control:
            sid = m.get("session_id")
            log.info("stop: session %s (%s)", sid, m.get("reason"))
            if self.runner is not None and self.runner.session_id == sid:
                await self._stop_runner()
            if self.session_id == sid:
                self.session_id = None

    # -- the connection ------------------------------------------------------------------------------------

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        delay = 1.0
        auth = {"Authorization": f"Bearer {self.settings.worker_token}"}
        while not self._stopping:
            try:
                async with connect(self.settings.ws_url, open_timeout=60, ping_interval=20, ping_timeout=30,
                                   max_size=None, additional_headers=auth) as ws:  # fmt: skip
                    await self._scan_videos()
                    await self._scan_devices()
                    await ws.send(json.dumps(self._hello()))
                    log.info("connected to %s (%d videos; cameras: %s)", self.settings.backend_url, len(self.videos),
                             ", ".join(self.devices) or "none")  # fmt: skip
                    delay = 1.0
                    await self._serve(ws)
            except InvalidStatus as e:
                code = e.response.status_code
                log.error("backend refused the connection (HTTP %s)%s", code,
                          ": check WORKER_TOKEN" if code in (401, 403) else "")  # fmt: skip
            except (OSError, TimeoutError, WebSocketException) as e:
                log.warning("connection: %s", e.__class__.__name__ + (f": {e}" if str(e) else ""))
            if self._stopping:
                break
            log.info("reconnecting in %.0f s (%d messages waiting)", delay, len(self.outbox))
            await asyncio.sleep(delay)
            delay = min(delay * 2, self.max_wait)

    async def _serve(self, ws) -> None:
        self.connected = True
        self.outbox.reset()
        self._wake.set()
        tasks = [asyncio.create_task(self._sender(ws)), asyncio.create_task(self._heartbeats()),
                 asyncio.create_task(self._watch_sources())]  # fmt: skip
        try:
            async for raw in ws:
                if isinstance(raw, bytes):
                    self._picture(raw)
                    continue
                m = json.loads(raw)
                kind = m.get("type")
                if kind == "ack":
                    self.outbox.ack(m.get("msg_ids", []))
                elif kind == "nack":
                    if m.get("retry"):
                        self._loop.call_later(RETRY_SECONDS, self._retry, m.get("msg_id"))
                    else:
                        log.warning("backend refused a message: %s", m.get("error"))
                        self.outbox.nack(m.get("msg_id"), retry=False)
                elif kind == "start":
                    asyncio.create_task(self._on_start(m))
                elif kind == "stop":
                    asyncio.create_task(self._on_stop(m))
        except ConnectionClosed as e:
            if e.rcvd and e.rcvd.code == REPLACED:
                self.replaced_by = e.rcvd.reason or "replaced by another worker"
                self._stopping = True
                log.error("%s: another worker is connected to the backend now, so this one has stopped. "
                          "Stop the other worker first, then start this one again.", self.replaced_by)  # fmt: skip
                await self._stop_runner()
            else:
                log.warning("connection closed (%s)", e.rcvd.code if e.rcvd else "no close frame")
        finally:
            self.connected = False
            self.live_msgs.clear()
            self.preview = None
            for t in tasks:
                t.cancel()

    def _picture(self, raw: bytes) -> None:
        """A browser camera's picture: passed on if it is for the session running now."""
        r = self.runner
        if r is not None and len(raw) > 16 and str(uuid.UUID(bytes=raw[:16])) == r.session_id:
            r.feed(raw[16:])

    def _retry(self, msg_id: str | None) -> None:
        self.outbox.nack(msg_id, retry=True)
        self._wake.set()

    async def _sender(self, ws) -> None:
        """One writer: stored and control messages in order first, then live state, then the newest frame."""
        while True:
            await self._wake.wait()
            self._wake.clear()
            while (item := self.outbox.next_unsent()) is not None:
                key, msg = item
                await ws.send(json.dumps(msg))
                self.outbox.mark_sent(key)
            while self.live_msgs:
                await ws.send(json.dumps(self.live_msgs.popleft()))
            if self.preview is not None:
                jpeg, self.preview = self.preview, None
                await ws.send(jpeg)

    async def _heartbeats(self) -> None:
        while True:
            r = self.runner
            self._live({"type": "heartbeat", "session_id": self.session_id, "fps": r.fps if r else None,
                        "queue": len(self.outbox)})  # fmt: skip
            await asyncio.sleep(self.heartbeat_every)

    async def _watch_sources(self) -> None:
        while True:
            await asyncio.sleep(SOURCE_SCAN_SECONDS)
            if await self._scan_videos():
                log.info("video folder changed: %d video(s)", len(self.videos))
                self._live({"type": "videos", "videos": self.videos})
            if await self._scan_devices():
                log.info("cameras changed: %s", ", ".join(self.devices) or "none")
                self._live({"type": "devices", "devices": self.devices})

    async def shutdown(self) -> None:
        self._stopping = True
        await self._stop_runner()
