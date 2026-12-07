"""The connection to the backend, against a stand-in server."""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from types import SimpleNamespace

from websockets.asyncio.server import serve

import service.client as client_mod
from service.client import WorkerClient
from service.settings import Settings


def _client(tmp_path, port: int) -> WorkerClient:
    settings = Settings(backend_url=f"http://127.0.0.1:{port}", worker_token="t", worker_id="laptop",
                        video_dir=tmp_path, model_size="s", runtime="ov-cpu", config_path=tmp_path / "c.yaml")  # fmt: skip
    return WorkerClient(settings, {}, SimpleNamespace(device="ov-cpu, yolo11s"))


def test_a_replaced_worker_stops_instead_of_reconnecting(tmp_path, monkeypatch):
    """Two workers that both reconnect would keep knocking each other off; the replaced one stops."""
    monkeypatch.setattr(client_mod, "list_devices", lambda: ["OBS Virtual Camera"])
    (tmp_path / "desk.mp4").write_bytes(b"")
    hellos = []

    async def backend(ws):
        hellos.append(json.loads(await ws.recv()))
        await ws.close(code=4000, reason="replaced by worker colab")

    async def main() -> WorkerClient:
        async with serve(backend, "127.0.0.1", 0) as server:
            c = _client(tmp_path, server.sockets[0].getsockname()[1])
            await asyncio.wait_for(c.run(), timeout=10)  # returns: no reconnecting
            return c

    c = asyncio.run(main())
    assert c.replaced_by == "replaced by worker colab"
    assert len(hellos) == 1
    assert hellos[0]["videos"] == ["desk.mp4"] and hellos[0]["devices"] == ["OBS Virtual Camera"]


def test_browser_camera_pictures_go_to_the_running_session(tmp_path, monkeypatch):
    """The worker says it takes browser cameras, asks for pictures, and passes on only its session's."""
    monkeypatch.setattr(client_mod, "list_devices", list)
    sid, other = uuid.uuid4(), uuid.uuid4()
    fed: list[bytes] = []
    got: dict = {}

    async def backend(ws):
        got["hello"] = json.loads(await ws.recv())
        c.runner = SimpleNamespace(session_id=str(sid), feed=fed.append, request_stop=lambda: None, join=lambda: None)
        threading.Thread(target=c.want_frame, args=(str(sid),)).start()  # as the pipeline thread does
        while (m := json.loads(await ws.recv()))["type"] != "next_frame":
            pass
        got["ask"] = m
        await ws.send(other.bytes + b"\xff\xd8not ours")  # another session's: dropped
        await ws.send(sid.bytes + b"\xff\xd8ours")
        await ws.send(b"short")  # too short to carry a session: dropped
        await asyncio.sleep(0.2)
        await ws.close(code=4000, reason="done")

    async def main() -> None:
        nonlocal c
        async with serve(backend, "127.0.0.1", 0) as server:
            c = _client(tmp_path, server.sockets[0].getsockname()[1])
            await asyncio.wait_for(c.run(), timeout=10)

    c = None
    asyncio.run(main())
    assert got["hello"]["features"] == ["browser"]
    assert got["ask"] == {"type": "next_frame", "session_id": str(sid)}
    assert fed == [b"\xff\xd8ours"]
