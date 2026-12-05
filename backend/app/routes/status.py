from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..deps import current_user, get_db, get_hub
from ..hub import Hub
from ..models import TrackingSession
from ..schemas import SessionOut, StatusOut
from ..store import session_out

router = APIRouter(prefix="/api", tags=["status"])


@router.get("/health")
def health() -> dict:
    """No login, no database: for Render's health check (and to wake the service)."""
    return {"ok": True}


@router.get("/status", response_model=StatusOut, dependencies=[Depends(current_user)])
def status(hub: Hub = Depends(get_hub)) -> StatusOut:
    """Is a worker connected, and which camera is running."""
    return hub.status()


@router.get("/sessions", response_model=list[SessionOut], dependencies=[Depends(current_user)])
def sessions(limit: int = Query(20, ge=1, le=200), db: Session = Depends(get_db)) -> list[SessionOut]:
    q = (select(TrackingSession).options(selectinload(TrackingSession.camera))
         .order_by(TrackingSession.started_at.desc()).limit(limit))  # fmt: skip
    return [session_out(s) for s in db.scalars(q)]
