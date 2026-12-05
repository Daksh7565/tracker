"""The connection to the backend, against a stand-in server."""

from __future__ import annotations

import asyncio
import json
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
