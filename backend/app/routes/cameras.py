from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..deps import current_user, get_db, get_hub
from ..hub import Hub, HubError
from ..models import Camera
from ..schemas import CameraIn, CameraOut, CameraPatch, SessionOut, StartIn

router = APIRouter(prefix="/api/cameras", tags=["cameras"], dependencies=[Depends(current_user)])


def _out(c: Camera, hub: Hub) -> CameraOut:
    out = CameraOut.model_validate(c)
    out.running = hub.active is not None and hub.active.camera_id == c.id
    return out


def _get(db: Session, camera_id: uuid.UUID) -> Camera:
    c = db.get(Camera, camera_id)
    if c is None:
        raise HTTPException(404, "Camera not found")
    return c


def _name_in_use(name: str) -> HTTPException:
    return HTTPException(409, f'Another camera is already called "{name}". Pick another name.')


def _check_name(db: Session, name: str, camera_id: uuid.UUID | None = None) -> None:
    """Two cameras in the list can't share a name, whatever the case (the database's index says the same)."""
    q = select(Camera.id).where(Camera.is_active.is_(True), func.lower(Camera.name) == func.lower(name))
    if camera_id is not None:
        q = q.where(Camera.id != camera_id)
    if db.scalar(q.limit(1)) is not None:
        raise _name_in_use(name)


def _commit(db: Session, name: str) -> None:
    try:
        db.commit()
    except IntegrityError as e:  # the same name added at the same moment by someone else
        db.rollback()
        raise _name_in_use(name) from e


@router.get("", response_model=list[CameraOut])
def list_cameras(include_removed: bool = False, db: Session = Depends(get_db), hub: Hub = Depends(get_hub)):
    q = select(Camera).order_by(Camera.created_at)
    if not include_removed:
        q = q.where(Camera.is_active.is_(True))
    return [_out(c, hub) for c in db.scalars(q)]


@router.post("", response_model=CameraOut, status_code=201)
def add_camera(body: CameraIn, db: Session = Depends(get_db), hub: Hub = Depends(get_hub)):
    _check_name(db, body.name)
    c = Camera(**body.model_dump())
    db.add(c)
    _commit(db, body.name)
    return _out(c, hub)


@router.patch("/{camera_id}", response_model=CameraOut)
def edit_camera(camera_id: uuid.UUID, body: CameraPatch, db: Session = Depends(get_db), hub: Hub = Depends(get_hub)):
    c = _get(db, camera_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("is_active") is False and hub.active is not None and hub.active.camera_id == c.id:
        raise HTTPException(409, "Stop the camera before removing it")
    changes = {k: v for k, v in changes.items() if v is not None}
    name, active = changes.get("name", c.name), changes.get("is_active", c.is_active)
    if active and ("name" in changes or not c.is_active):  # renamed, or put back in the list
        _check_name(db, name, c.id)
    for k, v in changes.items():
        setattr(c, k, v)
    _commit(db, name)
    return _out(c, hub)


@router.delete("/{camera_id}", status_code=204)
def remove_camera(camera_id: uuid.UUID, db: Session = Depends(get_db), hub: Hub = Depends(get_hub)) -> None:
    """Hides the camera; its sessions and time stay."""
    c = _get(db, camera_id)
    if hub.active is not None and hub.active.camera_id == c.id:
        raise HTTPException(409, "Stop the camera before removing it")
    c.is_active = False
    db.commit()


@router.post("/{camera_id}/start", response_model=SessionOut)
async def start(camera_id: uuid.UUID, body: StartIn | None = Body(None), hub: Hub = Depends(get_hub)):
    """Starts tracking this camera; a camera already running is stopped first (one at a time)."""
    try:
        return await hub.start_camera(camera_id, loop=(body or StartIn()).loop)
    except HubError as e:
        raise HTTPException(e.status_code, e.detail) from e


@router.post("/{camera_id}/stop", response_model=SessionOut)
async def stop(camera_id: uuid.UUID, hub: Hub = Depends(get_hub)):
    try:
        return await hub.stop_camera(camera_id)
    except HubError as e:
        raise HTTPException(e.status_code, e.detail) from e
