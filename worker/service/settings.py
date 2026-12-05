"""Worker settings: machine-specific ones from worker/.env or the environment, pipeline ones from config.yaml.

Environment variables win over worker/.env; command-line options win over both.
"""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass
from pathlib import Path

WORKER_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = WORKER_DIR.parent


def read_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


@dataclass
class Settings:
    backend_url: str  # http(s)://host[:port] of the backend
    worker_token: str
    worker_id: str
    video_dir: Path  # relative camera paths are looked up here
    model_size: str  # n | s | m | l | x | auto (m on an NVIDIA GPU, else s)
    runtime: str  # auto | ort-cuda | ort-cpu | ov-cpu | ov-gpu
    config_path: Path
    faces: bool = True

    @property
    def ws_url(self) -> str:
        url = self.backend_url.rstrip("/")
        for http, ws in (("https://", "wss://"), ("http://", "ws://")):
            if url.startswith(http):
                url = ws + url[len(http) :]
        return url + "/ws/worker"

    @classmethod
    def load(cls, env_file: Path | None = None, **overrides) -> Settings:
        env = read_env_file(env_file or WORKER_DIR / ".env")
        env.update({k: v for k, v in os.environ.items() if k in (
            "BACKEND_URL", "WORKER_TOKEN", "WORKER_ID", "VIDEO_DIR", "MODEL_SIZE", "RUNTIME")})  # fmt: skip
        get = lambda key, default=None: overrides.get(key.lower()) or env.get(key) or default  # noqa: E731
        missing = [k for k in ("BACKEND_URL", "WORKER_TOKEN") if not get(k)]
        if missing:
            raise SystemExit(f"Set {' and '.join(missing)} in worker/.env or the environment "
                             "(see worker/.env.example).")  # fmt: skip
        video_dir = Path(get("VIDEO_DIR", REPO_DIR / "samples"))
        return cls(
            backend_url=get("BACKEND_URL"),
            worker_token=get("WORKER_TOKEN"),
            worker_id=get("WORKER_ID", socket.gethostname()),
            video_dir=video_dir if video_dir.is_absolute() else (WORKER_DIR / video_dir).resolve(),
            model_size=get("MODEL_SIZE", "auto"),
            runtime=get("RUNTIME", "auto"),
            config_path=Path(overrides.get("config") or WORKER_DIR / "config.yaml"),
            faces=not overrides.get("no_faces", False),
        )
