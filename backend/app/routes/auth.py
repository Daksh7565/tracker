from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..deps import current_user, get_db, get_settings
from ..models import User
from ..schemas import LoginIn, TokenOut, UserOut
from ..security import make_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> TokenOut:
    user = db.scalars(select(User).where(func.lower(User.email) == body.email.strip().lower())).first()
    if not verify_password(user.password_hash if user else None, body.password):
        raise HTTPException(401, "Wrong email or password")
    return TokenOut(access_token=make_token(user.id, settings.jwt_secret, settings.jwt_hours),
                    expires_in=int(settings.jwt_hours * 3600))  # fmt: skip


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> User:
    return user
