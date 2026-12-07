"""Activity engine: features, rules, smoothing, timeline, filters and the full pipeline on fake models."""

import numpy as np

from vision.activity import (
    AWAY, IDLE, PHONE, WORKING, ActivityParams, ObjectMemory, StateSmoother, Timeline, TrackVerifier, VerifyParams,
    compute_features, people_on_screens, raw_label,
)  # fmt: skip
from vision.activity.features import body_scale
from vision.models import COCO_NAMES, Detections
from vision.pipeline import Pipeline

P = ActivityParams()
PERSON_BOX = np.array([60, 30, 140, 200], np.float32)


def person_kpts(dx: float = 0.0, dy: float = 0.0, wrist_y: float = 160.0) -> np.ndarray:
    """A seated person facing the camera; shoulders 40 px apart (body scale 40)."""
    k = np.zeros((17, 3), np.float32)
    pts = {
        0: (100, 50), 1: (95, 45), 2: (105, 45), 3: (88, 48), 4: (112, 48),  # face
        5: (80, 90), 6: (120, 90), 7: (75, 130), 8: (125, 130),  # shoulders, elbows
        9: (90, wrist_y), 10: (110, wrist_y), 11: (85, 180), 12: (115, 180),  # wrists, hips
    }  # fmt: skip
    for i, (x, y) in pts.items():
        k[i] = (x + dx, y + dy, 0.9)
    return k


def objects(*items: tuple[str, tuple[float, float, float, float]]) -> Detections:
    if not items:
        return Detections.empty()
    return Detections(
        np.array([b for _, b in items], np.float32), np.full(len(items), 0.8, np.float32),
        np.array([COCO_NAMES.index(c) for c, _ in items], np.int64),
    )  # fmt: skip


def label_for(kpts, objs) -> str | None:
    return raw_label(compute_features(kpts, PERSON_BOX, objs, P), P)


# --- features and rules ---------------------------------------------------------------------------


def test_body_scale_is_shoulder_width():
    assert abs(body_scale(person_kpts(), PERSON_BOX) - 54.0) < 1  # max(40 shoulders, 0.6 x 90 torso)


def test_phone_in_hand_beats_working():
    objs = objects(("cell phone", (85, 150, 100, 170)), ("laptop", (70, 165, 140, 200)))
    assert label_for(person_kpts(), objs) == PHONE


def test_phone_at_the_ear():
    k = person_kpts(wrist_y=60)  # hand raised to the head
    assert label_for(k, objects(("cell phone", (80, 40, 92, 62)))) == PHONE


def test_someone_elses_phone_is_ignored():
    assert label_for(person_kpts(), objects(("cell phone", (400, 150, 415, 170)))) == IDLE


def test_hands_at_keyboard_is_working():
    assert label_for(person_kpts(), objects(("keyboard", (80, 170, 130, 185)))) == WORKING


def test_walking_past_a_desk_is_idle_but_a_phone_still_counts():
    keyboard = ("keyboard", (80, 170, 130, 185))
    walking = compute_features(person_kpts(), PERSON_BOX, objects(keyboard), P, speed=0.6)
    assert raw_label(walking) == IDLE
    on_phone = compute_features(person_kpts(), PERSON_BOX, objects(("cell phone", (85, 150, 100, 170))), P, speed=0.6)
    assert raw_label(on_phone) == PHONE


def test_far_from_any_work_object_is_idle():
    assert label_for(person_kpts(), objects(("laptop", (400, 150, 480, 200)))) == IDLE


def test_profile_turned_away_from_laptop_is_idle():
    k = person_kpts()
    k[[2, 4], 2] = 0.0  # right eye and ear hidden: profile view, nose left of the left ear = looking left...
    k[0, :2], k[3, :2] = (85, 50), (100, 48)
    assert label_for(k, objects(("laptop", (150, 140, 230, 200)))) == IDLE  # ...laptop on the right
    assert label_for(k, objects(("laptop", (-40, 140, 40, 200)))) == WORKING  # laptop on the left


def test_no_body_points_gives_no_vote():
    assert label_for(np.zeros((17, 3), np.float32), objects()) is None


# --- smoother -------------------------------------------------------------------------------------


def test_single_bad_frames_do_not_flip_the_state():
    s = StateSmoother(window_seconds=3, dwell_seconds=3)
    for i in range(100):
        t = i / 10
        s.update(t, PHONE if i % 7 == 0 else WORKING, first_seen=0.0)
    assert s.state == WORKING


def test_first_state_is_backdated_to_first_seen():
    s = StateSmoother(3, 3)
    switch = None
    for i in range(40):
        switch = s.update(1.0 + i / 10, WORKING, first_seen=1.0) or switch
    assert s.state == WORKING and switch == 1.0


def test_switch_is_backdated_to_when_the_new_label_took_over():
    s = StateSmoother(3, 3, {PHONE: 2})
    for i in range(50):
        s.update(i / 10, WORKING, first_seen=0.0)
    switches = []
    for i in range(50, 100):
        sw = s.update(i / 10, PHONE)
        if sw is not None:
            switches.append((sw, i / 10))
    ((switch_at, decided_at),) = switches
    assert s.state == PHONE
    assert switch_at == 5.0  # dated from where the phone run began...
    assert decided_at >= 6.5 + 2.0  # ...though decided only after phone held the majority (from 6.5 s) for 2 s


def test_unclear_window_resets_the_candidate():
    s = StateSmoother(3, 3)
    for i in range(40):
        s.update(i / 10, WORKING, first_seen=0.0)
    for i in range(40, 80):  # alternating: never a clear majority for phone
        s.update(i / 10, PHONE if i % 2 else IDLE)
    assert s.state == WORKING


# --- timeline -------------------------------------------------------------------------------------


def test_timeline_segments_and_totals():
    tl = Timeline()
    tl.set_state(1, WORKING, 0.0)
    tl.set_state(1, WORKING, 5.0)  # same state: no new segment
    tl.set_state(1, PHONE, 10.0)
    tl.set_state(2, IDLE, 3.0)
    tl.set_state(1, AWAY, 12.0)
    segs = tl.close_all(20.0)
    assert [(s.track_id, s.state, s.start, s.end) for s in segs] == [
        (1, WORKING, 0.0, 10.0), (1, PHONE, 10.0, 12.0), (1, AWAY, 12.0, 20.0), (2, IDLE, 3.0, 20.0),
    ]  # fmt: skip
    assert tl.totals(segs) == {1: {WORKING: 10.0, PHONE: 2.0, AWAY: 8.0}, 2: {IDLE: 17.0}}


def test_zero_length_segments_are_dropped():
    tl = Timeline()
    tl.set_state(1, WORKING, 2.0)
    tl.set_state(1, IDLE, 2.0)
    assert [s.state for s in tl.close_all(4.0)] == [IDLE]


# --- filters --------------------------------------------------------------------------------------


def test_person_inside_a_monitor_is_flagged():
    people = Detections(np.array([[110, 20, 150, 80], [0, 0, 100, 200]], np.float32), np.array([0.7, 0.9], np.float32),
                        np.zeros(2, np.int64), np.zeros((2, 17, 3), np.float32))  # fmt: skip
    mask = people_on_screens(people, objects(("tv", (100, 10, 200, 90))))
    assert mask.tolist() == [True, False]


def _verify(score: float, moving: bool, seconds: float = 10.0, jitter: float = 0.0) -> str:
    v = TrackVerifier(VerifyParams(min_seconds=1, max_seconds=8))
    rng = np.random.default_rng(0)
    status = "pending"
    for i in range(int(seconds * 10)):
        t = i / 10
        shift = 34.0 * t if moving else 0.0  # walks 340 px (two box heights) over 10 s
        box = PERSON_BOX + np.array([shift, 0, shift, 0]) + rng.normal(0, jitter, 4)
        status = v.update(1, t, 0.0, score, box)
    return status


def test_confident_track_becomes_a_person():
    assert _verify(0.8, moving=False) == "person"


def test_low_score_still_track_is_a_ghost():
    assert _verify(0.3, moving=False) == "ghost"
    assert _verify(0.3, moving=False, jitter=8.0) == "ghost"  # box jitter is not movement


def test_low_score_but_moving_is_a_person():
    assert _verify(0.3, moving=True) == "person"


# --- pipeline with fake models --------------------------------------------------------------------


class FakeModel:
    def __init__(self, frames):
        self.frames, self.i = frames, 0

    def __call__(self, frame):
        d = self.frames[min(self.i, len(self.frames) - 1)]
        self.i += 1
        return d


def people(*rows) -> Detections:
    """rows: (box, score, kpts)"""
    if not rows:
        return Detections.empty(with_keypoints=True)
    return Detections(np.array([r[0] for r in rows], np.float32), np.array([r[1] for r in rows], np.float32),
                      np.zeros(len(rows), np.int64), np.stack([r[2] for r in rows]))  # fmt: skip


CFG = {
    "models": {"detect": {"every_n_frames": 1}},
    "tracker": {"grace_seconds": 2.0},
    "activity": {"window_seconds": 3, "dwell_seconds": 3, "phone_dwell_seconds": 2},
    "filters": {"verify": {"min_seconds": 1, "max_seconds": 4, "min_median_score": 0.5, "min_motion": 0.15}},
}


def test_pipeline_working_then_away_and_ghost_ignored():
    worker = (PERSON_BOX, 0.9, person_kpts())
    jacket = (np.array([300, 30, 380, 200], np.float32), 0.55, person_kpts(dx=240))
    jacket_low = (jacket[0], 0.3, jacket[2])
    keyboard = objects(("keyboard", (80, 170, 130, 185)))
    # 10 s at 10 fps: worker at the keyboard; jacket scores 0.55 once (gets an ID), then 0.3, never moves.
    # Then the worker leaves at t=10 s and the clip ends at t=15 s.
    pose_frames = [people(worker, jacket)] * 2 + [people(worker, jacket_low)] * 98 + [people(jacket_low)] * 51
    pipe = Pipeline(CFG, FakeModel(pose_frames), FakeModel([keyboard]))
    t = 0.0
    for i in range(len(pose_frames)):
        t = i / 10
        r = pipe.process(t, None)
        assert set(r.ms) == {"objects", "body", "faces", "tracking"} and min(r.ms.values()) >= 0  # for the stats line
    segs = pipe.finish(t)
    by_track = {}
    for s in segs:
        by_track.setdefault(s.track_id, []).append((s.state, round(s.start, 1), round(s.end, 1)))
    assert list(by_track) == [1]  # the jacket (ID 2) never reaches the timeline
    assert by_track[1] == [(WORKING, 0.0, 9.9), (AWAY, 9.9, 15.0)]  # away from the last sighting


# --- object memory --------------------------------------------------------------------------------


def test_object_memory_bridges_missed_detections():
    mem = ObjectMemory(["laptop", "tv"], memory_seconds=10)
    laptop = objects(("laptop", (100, 100, 200, 160)))
    mem.update(laptop, 0.0)
    assert len(mem.current()) == 0  # one sighting could be a false detection
    mem.update(laptop, 0.2)
    for t in (1.0, 5.0, 10.2):  # the detector misses it from here on
        mem.update(objects(), t)
        assert len(mem.current()) == 1
    mem.update(objects(), 10.3)  # 10.1 s since last seen
    assert len(mem.current()) == 0


def test_object_memory_never_remembers_phones():
    mem = ObjectMemory(["laptop"], memory_seconds=10)
    both = objects(("laptop", (100, 100, 200, 160)), ("cell phone", (300, 100, 310, 120)))
    mem.update(both, 0.0)
    mem.update(both, 0.2)
    merged = mem.merged_with(objects())  # next frame: no phone detected
    assert [COCO_NAMES[c] for c in merged.class_ids] == ["laptop"]
    merged = mem.merged_with(both)
    assert sorted(COCO_NAMES[c] for c in merged.class_ids) == ["cell phone", "laptop"]


def test_ghost_that_later_moves_keeps_its_time():
    still = (np.array([300, 30, 380, 200], np.float32), 0.3, person_kpts(dx=240))
    frames = [people((still[0], 0.6, still[2]))] * 2 + [people(still)] * 98  # 10 s still, low score
    for i in range(1, 41):  # then gets up and walks 160 px to the right over 4 s
        box = still[0] + np.array([4 * i, 0, 4 * i, 0], np.float32)
        frames.append(people((box, 0.3, person_kpts(dx=240 + 4 * i))))
    pipe = Pipeline(CFG, FakeModel(frames), FakeModel([objects()]))
    statuses = []
    for i in range(len(frames)):
        r = pipe.process(i / 10, None)
        statuses.append(r.people[0].status)
    assert statuses[60] == "ghost" and statuses[-1] == "person"
    segs = pipe.finish(len(frames) / 10 - 0.1)
    assert segs[0].track_id == 1 and segs[0].start == 0.0  # time from the first sighting is kept
