"""Tests run on a throwaway SQLite file with made-up secrets: no Neon, no backend/.env."""

from __future__ import annotations

import base64
import math
import random
import struct
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import User
from app.security import hash_password

WORKER_TOKEN = "w" * 40
ADMIN_EMAIL, ADMIN_PASSWORD = "admin@example.com", "correct horse battery"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
                    jwt_secret="j" * 40, worker_token=WORKER_TOKEN)  # fmt: skip


@pytest.fixture
def app(settings):
    app = create_app(settings, create_tables=True, watchdog=False)
    with app.state.sessionmaker.begin() as db:
        db.add(User(email=ADMIN_EMAIL, password_hash=hash_password(ADMIN_PASSWORD)))
    return app


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth(client) -> dict:
    r = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def camera(client, auth) -> dict:
    r = client.post("/api/cameras", json={"name": "Desk cam", "source_type": "file", "source_uri": "/videos/a.mp4"},
                    headers=auth)  # fmt: skip
    assert r.status_code == 201, r.text
    return r.json()


def worker_headers(token: str = WORKER_TOKEN) -> dict:
    return {"Authorization": f"Bearer {token}"}


def hello(session_id=None, features=None) -> dict:
    msg = {"type": "hello", "worker_id": "test-worker", "version": "0.5", "device": "cpu",
           "session_id": str(session_id) if session_id else None}  # fmt: skip
    return msg | ({"features": features} if features is not None else {})


def iso(t: datetime) -> str:
    return t.isoformat()


def fingerprint(seed: int) -> str:
    rng = random.Random(seed)
    v = [rng.gauss(0, 1) for _ in range(128)]
    n = math.sqrt(sum(x * x for x in v))
    return base64.b64encode(struct.pack("<128f", *(x / n for x in v))).decode()


def person_msg(pid, label, first_seen, faces=2, kind="person_created") -> dict:
    return {"type": kind, "msg_id": f"p-{uuid.uuid4().hex[:8]}", "id": str(pid), "label": label,
            "first_seen_at": iso(first_seen), "thumbnail": base64.b64encode(b"\xff\xd8fakejpeg\xff\xd9").decode(),
            "embeddings": [{"vector": fingerprint(i), "quality": 0.5 + i / 10} for i in range(faces)]}  # fmt: skip


def segment_msg(sid, seg_id, state, start, end=None, person=None, kind=None) -> dict:
    return {"type": kind or ("segment_closed" if end else "segment_opened"), "msg_id": f"s-{uuid.uuid4().hex[:8]}",
            "id": str(seg_id), "session_id": str(sid), "person_id": str(person) if person else None,
            "state": state, "started_at": iso(start), "ended_at": iso(end) if end else None}  # fmt: skip


def now() -> datetime:
    return datetime.now(UTC)


def ago(seconds: float) -> datetime:
    return now() - timedelta(seconds=seconds)
