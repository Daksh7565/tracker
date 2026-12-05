"""Face re-ID logic: gallery, identity decisions and per-person time. Uses made-up fingerprints, no models."""

import numpy as np

from vision.activity import Segment, merge_by_person
from vision.faces import FaceSample, Gallery, IdentityManager, IdentityParams, head_box

RNG = np.random.default_rng(7)
BASE = {name: v / np.linalg.norm(v) for name, v in ((n, RNG.normal(size=128)) for n in "ABCD")}
THUMB = np.zeros((112, 112, 3), np.uint8)


def face_of(name: str, noise: float = 0.3, quality: float = 0.8) -> FaceSample:
    v = BASE[name] + noise * RNG.normal(size=128) / np.sqrt(128)
    return FaceSample((v / np.linalg.norm(v)).astype(np.float32), quality, 80.0, THUMB)


class FakeReader:
    """Who is in front of the camera is passed as the 'frame': a dict track box x1 -> name (or None)."""

    def __call__(self, frame, kpts, box):
        name = frame.get(int(box[0]))
        return face_of(name) if name else None


def box(x: int) -> np.ndarray:
    return np.array([x, 0, x + 50, 150], np.float32)


KPTS = np.zeros((17, 3), np.float32)
P = IdentityParams(collect_seconds=10, faces_to_decide=3, check_every_seconds=0.3)


def run(ids: IdentityManager, track: int, x: int, name, t0: float, t1: float, verified=True):
    """Show `track` at box x for t0..t1 (10 fps). Returns the decision, if any."""
    out = None
    for i in range(int(round((t1 - t0) * 10))):
        d = ids.observe(track, t0 + i / 10, t0, {x: name}, KPTS, box(x), verified)
        out = out or d
    return out


# --- gallery --------------------------------------------------------------------------------------


def test_gallery_labels_count_up_and_keep_the_best_faces():
    g = Gallery(max_per_person=3)
    p1 = g.add_person([face_of("A").embedding], [0.5], THUMB)
    p2 = g.add_person([face_of("B").embedding], [0.5], THUMB)
    assert (p1.label, p2.label) == ("Person 1", "Person 2")
    g.learn(p1.id, [face_of("A").embedding for _ in range(4)], [0.9, 0.1, 0.7, 0.3])
    assert g.persons[p1.id].qualities == [0.9, 0.7, 0.5]


def test_gallery_match_needs_threshold_and_margin():
    g = Gallery()
    a = g.add_person([face_of("A").embedding], [0.8], THUMB)
    g.add_person([face_of("B").embedding], [0.8], THUMB)
    probe = np.stack([face_of("A").embedding])
    assert g.match(probe, list(g.persons), 0.363, 0.05).person_id == a.id
    assert g.match(np.stack([face_of("C").embedding]), list(g.persons), 0.363, 0.05).person_id is None
    twin = g.add_person([face_of("A").embedding], [0.8], THUMB)  # two near-identical people: too close to call
    m = g.match(probe, [a.id, twin.id], 0.363, 0.05)
    assert m.person_id is None and m.best >= 0.363


def test_gallery_save_and_load(tmp_path):
    g = Gallery()
    p = g.add_person([face_of("A").embedding, face_of("A").embedding], [0.9, 0.4], THUMB)
    g.save(tmp_path / "gallery")
    h = Gallery.load(tmp_path / "gallery")
    assert h.next_number == 2 and h.persons[p.id].label == "Person 1"
    assert np.allclose(h.persons[p.id].embeddings[0], p.embeddings[0])
    assert h.persons[p.id].thumbnail.shape == (112, 112, 3)


# --- identity -------------------------------------------------------------------------------------


def test_new_face_becomes_a_new_person_at_the_end_of_the_window():
    ids = IdentityManager(FakeReader(), Gallery(), P)
    assert run(ids, 1, 100, "A", 0.0, 9.9) is None  # still collecting
    d = run(ids, 1, 100, "A", 0.0, 10.5)
    assert d.new and d.label == "Person 1"


def test_person_who_leaves_and_returns_gets_the_same_person():
    ids = IdentityManager(FakeReader(), Gallery(), P)
    first = run(ids, 1, 100, "A", 0.0, 10.5)
    ids.track_removed(1, 15.0, verified=True)
    back = run(ids, 7, 100, "A", 40.0, 42.0)  # 3 faces in ~1 s: decided early
    assert back is not None and not back.new and back.person_id == first.person_id
    assert ids.owner == {1: first.person_id, 7: first.person_id}


def test_only_people_who_are_away_are_candidates():
    ids = IdentityManager(FakeReader(), Gallery(), P)
    a = run(ids, 1, 100, "A", 0.0, 10.5)
    # Track 2 looks like A, but A is in view on track 1: it can't be A, so it becomes someone new.
    d = run(ids, 2, 300, "A", 11.0, 21.5)
    assert d.new and d.person_id != a.person_id


def test_returning_person_is_told_apart_from_another_away_person():
    ids = IdentityManager(FakeReader(), Gallery(), P)
    a = run(ids, 1, 100, "A", 0.0, 10.5)
    b = run(ids, 2, 300, "B", 0.0, 10.5)
    ids.track_removed(1, 12.0, verified=True)
    ids.track_removed(2, 12.0, verified=True)
    assert run(ids, 3, 300, "B", 20.0, 22.0).person_id == b.person_id
    assert run(ids, 4, 100, "A", 20.0, 22.0).person_id == a.person_id


def test_track_without_faces_stays_unidentified():
    ids = IdentityManager(FakeReader(), Gallery(), P)
    assert run(ids, 1, 100, None, 0.0, 15.0) is None
    assert ids.track_removed(1, 20.0, verified=True) is None
    assert 1 not in ids.owner and len(ids.gallery) == 0


def test_late_first_face_is_decided_at_once():
    ids = IdentityManager(FakeReader(), Gallery(), P)
    run(ids, 1, 100, None, 0.0, 12.0)  # back to the camera for 12 s
    d = run(ids, 1, 100, "A", 0.0, 13.5)
    assert d is not None and d.new


def test_unverified_tracks_never_create_people():
    ids = IdentityManager(FakeReader(), Gallery(), P)
    assert run(ids, 1, 100, "A", 0.0, 12.0, verified=False) is None
    assert ids.track_removed(1, 15.0, verified=False) is None
    assert len(ids.gallery) == 0


def test_track_that_leaves_early_is_decided_when_it_ends():
    ids = IdentityManager(FakeReader(), Gallery(), P)
    run(ids, 1, 100, "A", 0.0, 2.0)
    d = ids.track_removed(1, 7.0, verified=True)
    assert d is not None and d.new


# --- per-person time ------------------------------------------------------------------------------


def test_merge_by_person_cuts_away_time_when_they_return():
    segs = [
        Segment(1, "working", 0.0, 10.0), Segment(1, "away", 10.0, 60.0),  # track 1 left at 10 s
        Segment(4, "idle", 30.0, 60.0),  # same person back at 30 s on track 4
        Segment(2, "phone", 0.0, 20.0), Segment(2, "away", 20.0, 60.0),  # unidentified
    ]  # fmt: skip
    merged = merge_by_person(segs, {1: "p", 4: "p"})
    rows = [(s.person, s.state, s.start, s.end) for s in merged]
    assert rows == [
        ("p", "working", 0.0, 10.0), ("p", "away", 10.0, 30.0), ("p", "idle", 30.0, 60.0),
        (None, "phone", 0.0, 20.0),  # unidentified: no away time (we can't know who left)
    ]  # fmt: skip


# --- head crop ------------------------------------------------------------------------------------


def test_head_box_needs_a_face_towards_the_camera():
    k = np.zeros((17, 3), np.float32)
    k[3:7] = [[90, 50, 0.9], [110, 50, 0.9], [80, 90, 0.9], [120, 90, 0.9]]  # ears + shoulders: seen from behind
    assert head_box(k, np.array([60, 30, 140, 200])) is None
    k[0:3] = [[100, 52, 0.9], [95, 45, 0.9], [105, 45, 0.9]]  # nose and eyes
    hb = head_box(k, np.array([60, 30, 140, 200]))
    assert hb is not None and hb[0] < 90 and hb[2] > 110 and hb[1] < 45 and hb[3] > 52
