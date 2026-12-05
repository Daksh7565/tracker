"""Shared FastAPI dependencies: database session, settings, hub, the logged-in admin."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime

from fastapi import Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import Settings
from .hub import Hub
from .models import User
from .reports import zone
from .security import read_token

_bearer = HTTPBearer(auto_error=False)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_hub(request: Request) -> Hub:
    return request.app.state.hub


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.sessionmaker() as db:
        yield db


def current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    uid = read_token(creds.credentials, settings.jwt_secret) if creds else None
    user = db.get(User, uid) if uid else None
    if user is None:
        raise HTTPException(401, "Log in first", headers={"WWW-Authenticate": "Bearer"})
    return user


class DayQuery:
    """?date=YYYY-MM-DD&tz=Area/City. Defaults: today in the given (or default) timezone."""

    def __init__(
        self,
        settings: Settings = Depends(get_settings),
        date_: date | None = Query(None, alias="date"),
        tz: str | None = Query(None, max_length=64, description="IANA timezone, e.g. Asia/Kolkata"),
    ) -> None:
        self.tz_name = tz or settings.default_timezone
        try:
            self.tz = zone(self.tz_name)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        self.day = date_ or datetime.now(UTC).astimezone(self.tz).date()
