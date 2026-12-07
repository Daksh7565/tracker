"""The FastAPI app. Run locally from backend/:

    .venv\\Scripts\\python -m uvicorn app.main:create_app --factory --reload
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware

from .config import Settings, get_settings
from .db import make_engine, make_sessionmaker
from .hub import Hub
from .models import Base
from .routes import auth, cameras, people, status


def create_app(settings: Settings | None = None, create_tables: bool = False, watchdog: bool = True) -> FastAPI:
    """`create_tables` is for tests (SQLite); real databases are set up with `alembic upgrade head`."""
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    engine = make_engine(settings.database_url)
    if create_tables:
        Base.metadata.create_all(engine)
    sm = make_sessionmaker(engine)
    hub = Hub(sm, settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await hub.load()
        task = asyncio.create_task(hub.watchdog()) if watchdog else None
        yield
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await hub.close()
        engine.dispose()

    app = FastAPI(title="Office Activity Tracker", version="0.5.0", lifespan=lifespan)
    app.state.settings, app.state.sessionmaker, app.state.hub = settings, sm, hub
    app.add_middleware(CORSMiddleware, allow_origins=settings.origins, allow_methods=["*"],
                       allow_headers=["Authorization", "Content-Type"])  # fmt: skip
    for r in (auth.router, cameras.router, people.router, status.router):
        app.include_router(r)

    @app.websocket("/ws/worker")
    async def worker_ws(ws: WebSocket) -> None:
        await hub.run_worker(ws)

    @app.websocket("/ws/live")
    async def live_ws(ws: WebSocket) -> None:
        await hub.run_browser(ws)

    @app.websocket("/ws/camera")
    async def camera_ws(ws: WebSocket) -> None:
        await hub.run_camera(ws)

    return app
