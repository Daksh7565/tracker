"""Control the tracker from the command line, until the dashboard exists (plan step 7).

Run from the repo folder with either Python environment:
    backend\\.venv\\Scripts\\python scripts\\control.py status
    backend\\.venv\\Scripts\\python scripts\\control.py add "Desk 1" pexels-8449543-hd_1920_1080_25fps.mp4
    backend\\.venv\\Scripts\\python scripts\\control.py start "Desk 1" [--loop]
    backend\\.venv\\Scripts\\python scripts\\control.py stop
    backend\\.venv\\Scripts\\python scripts\\control.py cameras | sessions | people [--tz Asia/Kolkata]

A camera's video path is looked up in the worker's VIDEO_DIR unless it is absolute.
Logs in with your admin email and password (asked once); the login token is kept for 12 hours in
outputs/.control-token, which is never committed. Backend: --url, or BACKEND_URL, default http://127.0.0.1:8765.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

import httpx

TOKEN_FILE = Path(__file__).resolve().parents[1] / "outputs" / ".control-token"


def login(http: httpx.Client, url: str, fresh: bool = False) -> dict:
    if not fresh and TOKEN_FILE.exists():
        saved = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
        if saved.get("url") == url:
            h = {"Authorization": f"Bearer {saved['token']}"}
            if http.get("/api/auth/me", headers=h).status_code == 200:
                return h
    email = os.environ.get("ADMIN_EMAIL") or input("Admin email: ")
    password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Password: ")
    r = http.post("/api/auth/login", json={"email": email, "password": password})
    if r.status_code != 200:
        sys.exit(f"Login failed: {r.json().get('detail')}")
    token = r.json()["access_token"]
    TOKEN_FILE.parent.mkdir(exist_ok=True)
    TOKEN_FILE.write_text(json.dumps({"url": url, "token": token}), encoding="utf-8")
    return {"Authorization": f"Bearer {token}"}


def check(r: httpx.Response):
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = r.text
        sys.exit(f"{r.status_code}: {detail}")
    return r.json() if r.content else None


def camera_by_name(http, h, name: str) -> dict:
    cams = check(http.get("/api/cameras", headers=h))
    match = [c for c in cams if c["name"].lower() == name.lower()]
    if not match:
        sys.exit(f"No camera named {name!r}. Cameras: {', '.join(c['name'] for c in cams) or 'none'}")
    return match[0]


def fmt(seconds: float) -> str:
    m, s = divmod(int(round(seconds)), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default=os.environ.get("BACKEND_URL", "http://127.0.0.1:8765"))
    ap.add_argument("--relogin", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("cameras")
    a = sub.add_parser("add")
    a.add_argument("name")
    a.add_argument("uri", help="video file (relative to the worker's VIDEO_DIR, or absolute) or rtsp:// URL")
    s = sub.add_parser("start")
    s.add_argument("name")
    s.add_argument("--loop", action="store_true", help="replay the video when it ends")
    sub.add_parser("stop")
    sub.add_parser("sessions")
    p = sub.add_parser("people")
    p.add_argument("--tz", default="UTC", help="IANA timezone for 'today', e.g. Asia/Kolkata")
    p.add_argument("--date", help="YYYY-MM-DD (default today)")
    args = ap.parse_args()

    url = args.url.rstrip("/")
    with httpx.Client(base_url=url, timeout=60) as http:
        h = login(http, url, args.relogin)
        if args.cmd == "status":
            st = check(http.get("/api/status", headers=h))
            w, sess = st["worker"], st["session"]
            print("Worker:", f"connected ({w['worker_id']}, {w['device']}, {w['fps'] or '-'} fps)"
                  if w["connected"] else "not connected")  # fmt: skip
            running = f"{sess['camera_name']} ({sess['status']}, since {sess['started_at']})" if sess else "nothing"
            print("Running:", running)
        elif args.cmd == "cameras":
            for c in check(http.get("/api/cameras", headers=h)):
                print(f"{'>' if c['running'] else ' '} {c['name']:<24} {c['source_type']:<5} {c['source_uri']}")
        elif args.cmd == "add":
            kind = "rtsp" if args.uri.lower().startswith("rtsp://") else "file"
            c = check(http.post("/api/cameras", headers=h,
                                json={"name": args.name, "source_type": kind, "source_uri": args.uri}))  # fmt: skip
            print(f"Added {c['name']!r} ({kind}: {c['source_uri']})")
        elif args.cmd == "start":
            cam = camera_by_name(http, h, args.name)
            sess = check(http.post(f"/api/cameras/{cam['id']}/start", headers=h, json={"loop": args.loop}))
            print(f"Started {cam['name']!r}: session {sess['id']} ({sess['status']})")
        elif args.cmd == "stop":
            sess = check(http.get("/api/status", headers=h))["session"]
            if not sess:
                sys.exit("Nothing is running.")
            ended = check(http.post(f"/api/cameras/{sess['camera_id']}/stop", headers=h))
            print(f"Stopped {ended['camera_name']!r} at {ended['ended_at']}")
        elif args.cmd == "sessions":
            for s_ in check(http.get("/api/sessions", headers=h, params={"limit": 10})):
                print(f"{s_['started_at'][:19]}  {s_['camera_name']:<22} {s_['status']:<8} {s_['end_reason'] or ''}"
                      f"{'  ' + s_['error'] if s_['error'] else ''}")  # fmt: skip
        elif args.cmd == "people":
            params = {"tz": args.tz} | ({"date": args.date} if args.date else {})
            data = check(http.get("/api/people", headers=h, params=params))
            print(f"{data['date']} ({data['timezone']})")
            print(f"{'person':<14}{'now':<14}{'working':>9}{'phone':>8}{'idle':>8}{'away':>8}{'active':>8}")
            rows = [(p["label"], p["current_state"], p["totals"]) for p in data["people"]]
            rows.append(("Unidentified", "", data["unidentified"]))
            for label, state, t in rows:
                pct = f"{t['active_pct']:.0f}%" if t["active_pct"] is not None else "-"
                print(f"{label:<14}{state:<14}{fmt(t['working']):>9}{fmt(t['phone']):>8}{fmt(t['idle']):>8}"
                      f"{fmt(t['away']):>8}{pct:>8}")  # fmt: skip


if __name__ == "__main__":
    main()
