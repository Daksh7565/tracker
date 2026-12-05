"""A pretend worker, to test the backend end to end without any video (plan step 5).

It plays one camera session: two people and one unidentified track change state on a fixed script.
Halfway through, it drops the connection, keeps working offline, reconnects, re-sends everything that
was not acknowledged, and also re-sends two messages that were (they must not count twice). At the
end it stops the camera through the admin API and checks the dashboard's totals against what it sent.

Run with the backend's Python while the backend is running (see README):

    backend\\.venv\\Scripts\\python scripts\\fake_worker.py --seconds 40

Needs ADMIN_EMAIL (and ADMIN_PASSWORD, or it asks). The worker token is read from backend/.env.
Its data goes to a camera named "Fake camera (test)"; remove it afterwards with
    backend\\.venv\\Scripts\\python -m app.cli purge-camera --name "Fake camera (test)"   (from backend/)
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import getpass
import json
import math
import os
import random
import struct
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

CAMERA_NAME = "Fake camera (test)"
ENV_FILE = Path(__file__).resolve().parent.parent / "backend" / ".env"
# A real 1x1 JPEG, sent as the "preview frame"
TINY_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/"
    "wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q=="
)


def now() -> datetime:
    return datetime.now(UTC)


def worker_token() -> str:
    if os.environ.get("WORKER_TOKEN"):
        return os.environ["WORKER_TOKEN"]
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("WORKER_TOKEN="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit(f"WORKER_TOKEN not found in {ENV_FILE} or the environment")


def fingerprint(seed: int) -> str:
    rng = random.Random(seed)
    v = [rng.gauss(0, 1) for _ in range(128)]
    n = math.sqrt(sum(x * x for x in v))
    return base64.b64encode(struct.pack("<128f", *(x / n for x in v))).decode()


class FakeWorker:
    """Sends like the real worker will: stored messages wait in an outbox until the backend acks them."""

    def __init__(self, url: str, token: str) -> None:
        self.url, self.token = url, token
        self.ws = None
        self.reader: asyncio.Task | None = None
        self.session_id: str | None = None
        self.outbox: dict[str, dict] = {}  # not yet acked, in send order
        self.acked: list[dict] = []
        self.nacks: list[dict] = []
        self.sent_at: dict[str, float] = {}
        self.ack_ms: list[float] = []
        self.commands: asyncio.Queue = asyncio.Queue()  # start / stop from the backend

    async def connect(self) -> None:
        self.ws = await connect(self.url, additional_headers={"Authorization": f"Bearer {self.token}"})
        await self.ws.send(json.dumps({"type": "hello", "worker_id": "fake-worker", "version": "step5",
                                       "device": "none", "session_id": self.session_id}))  # fmt: skip
        self.reader = asyncio.create_task(self._read(self.ws))
        for m in list(self.outbox.values()):  # catch up after a drop
            await self.send(m)

    async def drop(self) -> None:
        ws, self.ws = self.ws, None
        await ws.close()
        self.reader.cancel()

    async def _read(self, ws) -> None:
        try:
            async for raw in ws:
                if isinstance(raw, bytes):
                    continue
                m = json.loads(raw)
                if m["type"] == "ack":
                    for i in m["msg_ids"]:
                        msg = self.outbox.pop(i, None)
                        if msg is not None:
                            self.acked.append(msg)
                            self.ack_ms.append(1000 * (time.perf_counter() - self.sent_at[i]))
                elif m["type"] == "nack":
                    self.nacks.append(m)
                    if not m.get("retry"):
                        self.outbox.pop(m.get("msg_id"), None)
                else:
                    await self.commands.put(m)
        except ConnectionClosed:
            pass

    async def send(self, msg: dict) -> None:
        """Live messages are simply lost while offline; stored ones stay in the outbox."""
        if self.ws is None:
            return
        if isinstance(msg, dict) and "msg_id" in msg:
            self.sent_at[msg["msg_id"]] = time.perf_counter()  # ack time is measured from the last send
        try:
            await self.ws.send(msg if isinstance(msg, bytes) else json.dumps(msg))
        except ConnectionClosed:
            pass

    async def store(self, msg: dict) -> None:
        msg["msg_id"] = uuid.uuid4().hex
        self.outbox[msg["msg_id"]] = msg
        await self.send(msg)

    async def drain(self, timeout: float) -> bool:
        end = time.monotonic() + timeout
        while self.outbox and time.monotonic() < end:
            await asyncio.sleep(0.2)
        return not self.outbox


class Script:
    """Who does what, and a ledger of every segment as the worker sees it."""

    def __init__(self, w: FakeWorker, sid: str) -> None:
        self.w, self.sid = w, sid
        self.ledger: dict[str, dict] = {}  # segment id -> {person, state, start, end}
        self.open: dict[str, str] = {}  # who -> open segment id
        self.states: dict[str, str] = {}

    async def person(self, pid: str, label: str, seed: int) -> None:
        await self.w.store({"type": "person_created", "id": pid, "label": label, "first_seen_at": now().isoformat(),
                            "thumbnail": base64.b64encode(TINY_JPEG).decode(),
                            "embeddings": [{"vector": fingerprint(seed * 10 + i), "quality": 0.6 - i / 20}
                                           for i in range(3)]})  # fmt: skip

    async def set_state(self, who: str, person: str | None, state: str | None) -> None:
        t = now()
        if who in self.open:
            sid = self.open.pop(who)
            seg = self.ledger[sid]
            seg["end"] = t
            await self.w.store({"type": "segment_closed", "id": sid, "session_id": self.sid, "person_id": seg["person"],
                                "state": seg["state"], "started_at": seg["start"].isoformat(),
                                "ended_at": t.isoformat()})  # fmt: skip
        if state is None:
            self.states.pop(who, None)
            return
        sid = str(uuid.uuid4())
        self.ledger[sid] = {"person": person, "state": state, "start": t, "end": None}
        self.open[who] = sid
        self.states[who] = state
        await self.w.store({"type": "segment_opened", "id": sid, "session_id": self.sid, "person_id": person,
                            "state": state, "started_at": t.isoformat(), "ended_at": None})  # fmt: skip

    def expected(self, ended_at: datetime, away_cap: timedelta) -> dict:
        out: dict = {}
        for seg in self.ledger.values():
            end = min(seg["end"] or ended_at, ended_at)
            if seg["state"] == "away":
                end = min(end, seg["start"] + away_cap)
            tot = out.setdefault(seg["person"], dict.fromkeys(("working", "phone", "idle", "away"), 0.0))
            tot[seg["state"]] += max(0.0, (end - seg["start"]).total_seconds())
        return out


async def live_loops(w: FakeWorker, script: Script, stop: asyncio.Event) -> None:
    """Heartbeat every 2 s, live state every 1 s, a preview frame 5 times a second."""
    tick = 0
    while not stop.is_set():
        if tick % 10 == 0:
            await w.send({"type": "heartbeat", "session_id": script.sid, "fps": 10.0, "queue": len(w.outbox)})
        if tick % 5 == 0:
            await w.send({"type": "live_state", "session_id": script.sid, "t": now().isoformat(),
                          "people": [{"who": k, "state": v} for k, v in script.states.items()]})  # fmt: skip
        await w.send(TINY_JPEG)
        tick += 1
        await asyncio.sleep(0.2)


async def run(args) -> int:
    email = os.environ.get("ADMIN_EMAIL") or input("Admin email: ")
    password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
    ws_url = args.url.replace("https://", "wss://").replace("http://", "ws://").rstrip("/") + "/ws/worker"
    T = args.seconds

    async with httpx.AsyncClient(base_url=args.url, timeout=60) as http:
        r = await http.post("/api/auth/login", json={"email": email, "password": password})
        if r.status_code != 200:
            print("Login failed:", r.status_code, r.json().get("detail"))
            return 1
        H = {"Authorization": f"Bearer {r.json()['access_token']}"}
        cams = (await http.get("/api/cameras", headers=H)).json()
        cam = next((c for c in cams if c["name"] == CAMERA_NAME), None)
        if cam is None:
            body = {"name": CAMERA_NAME, "source_type": "file", "source_uri": "fake://no-video"}
            cam = (await http.post("/api/cameras", headers=H, json=body)).json()

        w = FakeWorker(ws_url, worker_token())
        await w.connect()
        await asyncio.sleep(0.5)  # let the hello land before asking for a start
        r = await http.post(f"/api/cameras/{cam['id']}/start", headers=H)
        if r.status_code != 200:
            print("Start failed:", r.status_code, r.json().get("detail"))
            return 1
        cmd = await asyncio.wait_for(w.commands.get(), 30)
        assert cmd["type"] == "start", cmd
        sid = w.session_id = cmd["session_id"]
        n = cmd["gallery"]["next_number"]
        print(f"session {sid} started; the gallery already had {len(cmd['gallery']['persons'])} people")
        await w.send({"type": "started", "session_id": sid, "started_at": now().isoformat()})

        s = Script(w, sid)
        stop = asyncio.Event()
        live = asyncio.create_task(live_loops(w, s, stop))
        A, B = str(uuid.uuid4()), str(uuid.uuid4())
        labels = {A: f"Person {n}", B: f"Person {n + 1}", None: "Unidentified"}

        async def at(frac: float) -> None:
            await asyncio.sleep(max(0.0, t_start + frac * T - time.monotonic()))

        t_start = time.monotonic()
        await s.person(A, labels[A], 1)
        await s.person(B, labels[B], 2)
        await s.set_state("A", A, "working")
        await s.set_state("B", B, "idle")
        await s.set_state("U", None, "idle")
        await at(0.25)
        await s.set_state("A", A, "phone")
        await at(0.40)
        await s.set_state("B", B, "working")
        await at(0.45)
        print(f"t={0.45 * T:.0f}s  dropping the connection for 3 s (work carries on offline)")
        await w.drop()
        await at(0.50)
        await s.set_state("U", None, None)  # the unidentified track leaves: no away for it
        await asyncio.sleep(max(0.0, t_start + 0.45 * T + 3 - time.monotonic()))
        unacked = len(w.outbox)
        await w.connect()
        for m in w.acked[:2]:  # duplicates of messages already saved
            await w.send(m)
        print(f"reconnected; re-sent {unacked} waiting messages and 2 duplicates")
        await at(0.60)
        await s.set_state("A", A, "working")
        await at(0.70)
        await s.set_state("B", B, "away")  # leaves; still away at the end
        await at(1.0)

        r = await http.post(f"/api/cameras/{cam['id']}/stop", headers=H)
        ended_at = datetime.fromisoformat(r.json()["ended_at"].replace("Z", "+00:00"))
        cmd = await asyncio.wait_for(w.commands.get(), 30)
        assert cmd["type"] == "stop", cmd
        for who, person in (("A", A), ("B", B)):  # the worker closes what is open, a moment after the stop
            await s.set_state(who, person, None)
        stop.set()
        await live
        ok_drain = await w.drain(120)
        await w.drop()

        day = s.ledger[next(iter(s.ledger))]["start"].date().isoformat()
        q = {"date": day, "tz": "UTC"}
        got = {pid: (await http.get(f"/api/people/{pid}/timeline", headers=H, params=q)).json()["totals"]
               for pid in (A, B)}  # fmt: skip
        overview = (await http.get("/api/overview", headers=H, params=q)).json()
        sessions = (await http.get("/api/sessions", headers=H, params={"limit": 1})).json()

    want = s.expected(ended_at, timedelta(minutes=30))  # the default away cap; it only bites after 30 min
    print()
    print(f"{'who':<14}{'state':<9}{'sent (s)':>10}{'stored (s)':>12}")
    failures = 0
    for pid in (A, B, None):
        for state in ("working", "phone", "idle", "away"):
            exp = round(want.get(pid, {}).get(state, 0.0), 1)
            if pid is None:
                if exp == 0:
                    continue
                stored = overview["unidentified"][state]  # the whole day's bucket: earlier runs add to it
                good = stored >= exp - 0.2
            else:
                stored = got[pid][state]
                good = abs(stored - exp) <= 0.2
            failures += not good
            print(f"{labels[pid]:<14}{state:<9}{exp:>10.1f}{stored:>12.1f}{'' if good else '   <-- MISMATCH'}")
    print()
    print(f"session ended as {sessions[0]['end_reason']!r}; all messages acked: {ok_drain}; "
          f"refused: {len(w.nacks)}")  # fmt: skip
    if w.ack_ms:
        ms = sorted(w.ack_ms)
        print(f"save + ack time per message: median {ms[len(ms) // 2]:.0f} ms, max {ms[-1]:.0f} ms "
              f"({len(ms)} messages)")  # fmt: skip
    for m in w.nacks:
        print("  refused:", m)
    ok = failures == 0 and ok_drain and not [m for m in w.nacks if not m.get("retry")]
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://127.0.0.1:8765", help="the backend")
    ap.add_argument("--seconds", type=float, default=40, help="length of the fake session")
    sys.exit(asyncio.run(run(ap.parse_args())))


if __name__ == "__main__":
    main()
