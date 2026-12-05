from __future__ import annotations

from datetime import UTC, datetime, timedelta

from conftest import ADMIN_EMAIL, ADMIN_PASSWORD

from app.security import make_token, read_token, verify_password


def test_login_and_me(client, auth):
    r = client.get("/api/auth/me", headers=auth)
    assert r.status_code == 200
    assert r.json()["email"] == ADMIN_EMAIL


def test_login_is_case_insensitive_on_email(client):
    r = client.post("/api/auth/login", json={"email": "  ADMIN@Example.com ", "password": ADMIN_PASSWORD})
    assert r.status_code == 200


def test_wrong_password_and_unknown_email_look_the_same(client):
    a = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": "nope"})
    b = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "nope"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_api_needs_a_token(client):
    for path in ("/api/cameras", "/api/people", "/api/status", "/api/overview", "/api/sessions"):
        assert client.get(path).status_code == 401, path
    assert client.get("/api/cameras", headers={"Authorization": "Bearer junk"}).status_code == 401
    assert client.get("/api/health").status_code == 200  # the one open route


def test_expired_and_forged_tokens(client, settings, app):
    with app.state.sessionmaker() as db:
        from app.models import User

        uid = db.query(User).one().id
    old = make_token(uid, settings.jwt_secret, 1, now=datetime.now(UTC) - timedelta(hours=2))
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401
    forged = make_token(uid, "x" * 40, 1)
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    assert read_token(forged, settings.jwt_secret) is None


def test_verify_password_without_user_is_false():
    assert verify_password(None, "anything") is False
