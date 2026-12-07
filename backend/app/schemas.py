"""Request and response shapes: the REST API, and the messages on the worker WebSocket.

Worker protocol (JSON text frames; binary frames are JPEG pictures: the worker's previews to the backend,
and a browser camera's pictures to the worker, each after the session's 16-byte UUID):
- Messages that must be stored (person_*, segment_*) carry a `msg_id`, unique per message.
  The backend answers {"type": "ack", "msg_ids": [...]} once it is saved, or
  {"type": "nack", "msg_id": ..., "error": ...} if it can never be saved (the worker should drop it).
  Re-sending a message is always safe: rows are keyed by the worker's own IDs.
- Face fingerprints travel as base64 of 128 little-endian float32 (512 bytes); thumbnails as base64 JPEG.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

State = Literal["working", "phone", "idle", "away"]

# -- REST ------------------------------------------------------------------------------------------


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str


# device: a camera on the worker's computer, by its name.
# browser: the camera of the phone or computer whose dashboard presses Start; source_uri is the side it
# starts with, "back" or "front".
SourceType = Literal["file", "rtsp", "device", "browser"]
BROWSER_SIDES = ("back", "front")


def _check_source(source_type: str | None, source_uri: str | None) -> None:
    if source_type == "browser" and source_uri is not None and source_uri not in BROWSER_SIDES:
        raise ValueError("a browser camera's source_uri must be back or front")


CameraName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class CameraIn(BaseModel):
    name: CameraName  # unique among the cameras in the list, case ignored (409 otherwise)
    source_type: SourceType = "file"
    source_uri: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def _source(self) -> CameraIn:
        _check_source(self.source_type, self.source_uri)
        return self


class CameraPatch(BaseModel):
    name: CameraName | None = None
    source_type: SourceType | None = None
    source_uri: str | None = Field(None, min_length=1, max_length=2000)
    is_active: bool | None = None

    @model_validator(mode="after")
    def _source(self) -> CameraPatch:
        _check_source(self.source_type, self.source_uri)
        return self


class CameraOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    source_type: str
    source_uri: str
    is_active: bool
    running: bool = False  # this camera has the current session


class StartIn(BaseModel):
    loop: bool = False  # replay a video file when it ends (for demos)


class SessionOut(BaseModel):
    id: uuid.UUID
    camera_id: uuid.UUID
    camera_name: str
    status: str
    started_at: datetime
    ended_at: datetime | None
    end_reason: str | None
    last_heartbeat_at: datetime | None
    error: str | None
    worker_id: str | None = None  # the worker that ran it ("laptop", "colab"); None before this was recorded
    worker_device: str | None = None  # its runtime and model, e.g. "ort-cuda, yolo11m"


class WorkerOut(BaseModel):
    connected: bool
    worker_id: str | None = None
    version: str | None = None
    device: str | None = None
    connected_at: datetime | None = None
    last_heartbeat_at: datetime | None = None
    fps: float | None = None
    queue: int | None = None
    videos: list[str] = []  # video files the worker can play (paths relative to its VIDEO_DIR)
    devices: list[str] = []  # cameras plugged into the worker's computer, by name


class KnownCameras(BaseModel):
    """The cameras a worker last reported, kept in memory after it disconnects (forgotten on restart)."""

    worker_id: str
    devices: list[str]
    at: datetime  # when they were last known to be there


class StatusOut(BaseModel):
    worker: WorkerOut
    session: SessionOut | None
    last_devices: KnownCameras | None = None  # only while no worker is connected; else see worker.devices


class Totals(BaseModel):
    working: float = 0.0
    phone: float = 0.0
    idle: float = 0.0
    away: float = 0.0
    active_seconds: float = 0.0  # working
    inactive_seconds: float = 0.0  # phone + idle + away
    active_pct: float | None = None  # working / all four; None with no time


class PersonOut(BaseModel):
    id: uuid.UUID
    label: str
    current_state: str  # working | phone | idle | away | left | not_monitored
    state_since: datetime | None
    first_seen_at: datetime
    last_seen_at: datetime
    has_thumbnail: bool
    totals: Totals


class PeopleOut(BaseModel):
    date: str
    timezone: str
    people: list[PersonOut]
    unidentified: Totals


class TimelineSegment(BaseModel):
    state: str
    start: datetime
    end: datetime
    open: bool  # still going
    capped: bool  # away cut at the "left for the day" limit
    camera_id: uuid.UUID
    session_id: uuid.UUID


class TimelineOut(BaseModel):
    date: str
    timezone: str
    segments: list[TimelineSegment]
    totals: Totals


class DayTotals(BaseModel):
    date: str
    totals: Totals


class DailyOut(BaseModel):
    timezone: str
    days: list[DayTotals]


class RankedPerson(BaseModel):
    id: uuid.UUID
    label: str
    totals: Totals


class OverviewOut(BaseModel):
    date: str
    timezone: str
    totals: Totals  # everyone, the Unidentified bucket included
    people: list[RankedPerson]  # people with time that day, by active % (highest first)
    unidentified: Totals


# -- worker WebSocket -------------------------------------------------------------------------------


class _Msg(BaseModel):
    model_config = ConfigDict(extra="ignore")


VideoList = Annotated[list[Annotated[str, Field(max_length=500)]], Field(max_length=1000)]
DeviceList = Annotated[list[Annotated[str, Field(max_length=200)]], Field(max_length=50)]


class Hello(_Msg):
    type: Literal["hello"]
    worker_id: str = Field(max_length=100)
    version: str = Field("", max_length=50)
    device: str = Field("", max_length=100)
    session_id: uuid.UUID | None = None  # the session it is still running, after a reconnect
    videos: VideoList = []  # video files in its VIDEO_DIR, offered on the Cameras page
    devices: DeviceList = []  # cameras plugged into its computer, by name, offered on the Cameras page
    features: Annotated[list[Annotated[str, Field(max_length=50)]], Field(max_length=20)] = []  # e.g. "browser"


class Videos(_Msg):
    """The worker's video folder changed (files added or removed)."""

    type: Literal["videos"]
    videos: VideoList


class Devices(_Msg):
    """The cameras plugged into the worker's computer changed."""

    type: Literal["devices"]
    devices: DeviceList


class Heartbeat(_Msg):
    type: Literal["heartbeat"]
    session_id: uuid.UUID | None = None
    fps: float | None = None
    queue: int | None = None


class NextFrame(_Msg):
    """The worker is ready for the next picture from a browser camera. It comes as a binary frame:
    the session's 16-byte UUID, then the JPEG."""

    type: Literal["next_frame"]
    session_id: uuid.UUID


class Started(_Msg):
    type: Literal["started"]
    session_id: uuid.UUID
    started_at: AwareDatetime  # the worker's clock at video time 0


class VideoEnded(_Msg):
    type: Literal["video_ended"]
    session_id: uuid.UUID
    at: AwareDatetime | None = None


class WorkerError(_Msg):
    type: Literal["error"]
    session_id: uuid.UUID | None = None
    message: str = Field(max_length=2000)


class FaceIn(_Msg):
    vector: str = Field(max_length=1000)  # base64, 512 bytes
    quality: float


class PersonMsg(_Msg):
    type: Literal["person_created", "person_updated"]
    msg_id: str = Field(max_length=64)
    id: uuid.UUID
    label: str = Field(max_length=50)
    first_seen_at: AwareDatetime
    last_seen_at: AwareDatetime | None = None
    thumbnail: str | None = Field(None, max_length=200_000)  # base64 JPEG
    embeddings: list[FaceIn] | None = Field(None, max_length=20)  # the full current set; replaces the stored one


class SegmentMsg(_Msg):
    type: Literal["segment_opened", "segment_closed"]
    msg_id: str = Field(max_length=64)
    id: uuid.UUID
    session_id: uuid.UUID
    person_id: uuid.UUID | None = None  # None = Unidentified; may be filled in by a later message
    state: State
    started_at: AwareDatetime
    ended_at: AwareDatetime | None = None


class LiveState(_Msg):
    model_config = ConfigDict(extra="allow")  # relayed to browsers as sent
    type: Literal["live_state"]
    session_id: uuid.UUID


WorkerMsg = Annotated[
    Hello | Videos | Devices | Heartbeat | NextFrame | Started | VideoEnded | WorkerError | PersonMsg | SegmentMsg
    | LiveState,
    Field(discriminator="type"),
]
