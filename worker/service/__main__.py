"""Run the worker: python -m service [--backend-url URL] [--video-dir DIR] [--size s] [--runtime ov-gpu]

Settings come from worker/.env (see worker/.env.example) or the environment; options here win.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time

import yaml

from .client import VERSION, WorkerClient
from .runner import load_models
from .settings import Settings


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m service", description="Office tracker worker")
    ap.add_argument("--backend-url", help="e.g. http://127.0.0.1:8765 or https://<your backend>")
    ap.add_argument("--video-dir", help="where relative camera paths are looked up")
    ap.add_argument("--size", dest="model_size", choices=["n", "s", "m", "l", "x", "auto"])
    ap.add_argument("--runtime", choices=["auto", "ort-cuda", "ort-cpu", "ov-cpu", "ov-gpu"])
    ap.add_argument("--worker-id")
    ap.add_argument("--config", help="default: worker/config.yaml")
    ap.add_argument("--no-faces", action="store_true", help="skip face re-ID")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")  # fmt: skip
    logging.getLogger("websockets").setLevel(logging.WARNING)
    settings = Settings.load(**{k: v for k, v in vars(args).items() if v})
    cfg = yaml.safe_load(settings.config_path.read_text(encoding="utf-8"))
    t = time.perf_counter()
    models = load_models(cfg, settings)
    logging.info("worker %s v%s: models ready in %.1f s (%s); videos from %s", settings.worker_id, VERSION,
                 time.perf_counter() - t, models.device, settings.video_dir)  # fmt: skip
    client = WorkerClient(settings, cfg, models)
    try:
        asyncio.run(client.run())
    except KeyboardInterrupt:
        logging.info("stopped")


if __name__ == "__main__":
    main()
