"""Admin commands. Run from backend/:

    .venv\\Scripts\\python -m app.cli create-admin --email you@example.com     (asks for the password)
    .venv\\Scripts\\python -m app.cli delete-user --email you@example.com
    .venv\\Scripts\\python -m app.cli purge-camera --name "Fake camera (test)"  (test data only)

The password is typed at a hidden prompt, or read from the ADMIN_PASSWORD environment variable
for scripts. It is never printed.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from sqlalchemy import delete, func, select

from .config import DatabaseSettings
from .db import make_engine, make_sessionmaker
from .models import ActivitySegment, Camera, Person, TrackingSession, User
from .security import MIN_PASSWORD_LENGTH, hash_password


def _password() -> str:
    pw = os.environ.get("ADMIN_PASSWORD")
    if pw is None:
        pw = getpass.getpass("Password: ")
        if getpass.getpass("Again: ") != pw:
            sys.exit("The passwords don't match.")
    if len(pw) < MIN_PASSWORD_LENGTH:
        sys.exit(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    return pw


def create_admin(db, email: str, reset: bool) -> str:
    email = email.strip().lower()
    user = db.scalars(select(User).where(func.lower(User.email) == email)).first()
    if user and not reset:
        sys.exit(f"{email} already exists. Add --reset-password to change its password.")
    pw_hash = hash_password(_password())
    if user:
        user.password_hash = pw_hash
        return f"Password changed for {email}."
    db.add(User(email=email, password_hash=pw_hash))
    return f"Admin {email} created."


def delete_user(db, email: str) -> str:
    n = db.execute(delete(User).where(func.lower(User.email) == email.strip().lower())).rowcount
    return f"Deleted {n} user(s)."


def purge_camera(db, name: str, yes: bool) -> str:
    """Delete a test camera with its sessions and time, and the people seen only on it (their faces too)."""
    cams = db.scalars(select(Camera).where(Camera.name == name)).all()
    if not cams:
        return f"No camera named {name!r}."
    cam_ids = [c.id for c in cams]
    sess_ids = list(db.scalars(select(TrackingSession.id).where(TrackingSession.camera_id.in_(cam_ids))))
    seg_q = select(ActivitySegment).where(ActivitySegment.camera_id.in_(cam_ids))
    segs = db.scalars(seg_q).all()
    person_ids = {s.person_id for s in segs if s.person_id}
    elsewhere = set(db.scalars(select(ActivitySegment.person_id).where(
        ActivitySegment.person_id.in_(person_ids), ActivitySegment.camera_id.not_in(cam_ids))))  # fmt: skip
    only_here = person_ids - elsewhere
    summary = (f"camera {name!r} x{len(cams)}: {len(sess_ids)} sessions, {len(segs)} segments, "
               f"{len(only_here)} people seen only there")  # fmt: skip
    if not yes and input(f"Delete {summary}? Type yes: ").strip().lower() != "yes":
        sys.exit("Nothing deleted.")
    db.execute(delete(ActivitySegment).where(ActivitySegment.camera_id.in_(cam_ids)))
    db.execute(delete(TrackingSession).where(TrackingSession.id.in_(sess_ids)))
    for p in db.scalars(select(Person).where(Person.id.in_(only_here))):
        db.delete(p)  # their face fingerprints go with them
    db.execute(delete(Camera).where(Camera.id.in_(cam_ids)))
    return f"Deleted {summary}."


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("create-admin", help="add the admin login (or change its password)")
    a.add_argument("--email", required=True)
    a.add_argument("--reset-password", action="store_true")
    d = sub.add_parser("delete-user")
    d.add_argument("--email", required=True)
    p = sub.add_parser("purge-camera", help="delete a test camera and everything recorded on it")
    p.add_argument("--name", required=True)
    p.add_argument("--yes", action="store_true", help="don't ask")
    args = ap.parse_args(argv)

    engine = make_engine(DatabaseSettings().database_url)
    with make_sessionmaker(engine).begin() as db:
        if args.cmd == "create-admin":
            msg = create_admin(db, args.email, args.reset_password)
        elif args.cmd == "delete-user":
            msg = delete_user(db, args.email)
        else:
            msg = purge_camera(db, args.name, args.yes)
    engine.dispose()
    print(msg)


if __name__ == "__main__":
    main()
