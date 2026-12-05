"""Camera names: two cameras in the list can't share one, whatever the case."""

from __future__ import annotations


def _add(client, auth, name: str, uri: str = "/videos/a.mp4"):
    return client.post("/api/cameras", headers=auth, json={"name": name, "source_type": "file", "source_uri": uri})


def test_a_name_in_use_is_refused(client, auth, camera):
    for name in ("Desk cam", "desk CAM", "  Desk cam  "):
        r = _add(client, auth, name)
        assert r.status_code == 409, name
        assert "already called" in r.json()["detail"]
    r = _add(client, auth, "  Desk 2 ")
    assert r.status_code == 201
    assert r.json()["name"] == "Desk 2"  # spaces around a name are dropped


def test_renaming_onto_another_name_is_refused(client, auth, camera):
    other = _add(client, auth, "Desk 2").json()
    r = client.patch(f"/api/cameras/{other['id']}", headers=auth, json={"name": "DESK CAM"})
    assert r.status_code == 409
    r = client.patch(f"/api/cameras/{camera['id']}", headers=auth, json={"name": "DESK CAM"})  # its own name
    assert r.status_code == 200 and r.json()["name"] == "DESK CAM"
    r = client.patch(f"/api/cameras/{other['id']}", headers=auth, json={"source_uri": "/videos/b.mp4"})
    assert r.status_code == 200  # no rename: no check


def test_a_removed_cameras_name_can_be_used_again(client, auth, camera):
    assert client.delete(f"/api/cameras/{camera['id']}", headers=auth).status_code == 204
    again = _add(client, auth, "Desk cam")
    assert again.status_code == 201
    # Putting the old one back would make two: refused.
    r = client.patch(f"/api/cameras/{camera['id']}", headers=auth, json={"is_active": True})
    assert r.status_code == 409
    names = [c["name"] for c in client.get("/api/cameras", headers=auth).json()]
    assert names == ["Desk cam"]
