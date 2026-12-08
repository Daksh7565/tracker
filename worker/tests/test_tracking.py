import numpy as np

from vision.models.yolo import Detections
from vision.tracking import ByteTracker, TrackerConfig, TrackState
from vision.tracking import kalman
from vision.tracking.dedupe import drop_same_person

FPS = 10


def dets(*items: tuple[list[float], float]) -> Detections:
    """Build Detections from (box, score) pairs."""
    if not items:
        return Detections.empty()
    boxes = np.array([b for b, _ in items], np.float32)
    scores = np.array([s for _, s in items], np.float32)
    return Detections(boxes, scores, np.zeros(len(items), np.int64))


def box_at(x: float, y: float = 100, w: float = 80, h: float = 200) -> list[float]:
    return [x, y, x + w, y + h]


def run(tracker: ByteTracker, frames: list[Detections], start_frame: int = 0):
    return [tracker.update(d, (start_frame + i) / FPS) for i, d in enumerate(frames)]


def test_kalman_follows_a_moving_box():
    mean, cov = kalman.initiate(kalman.xyxy_to_cxcywh(np.array(box_at(0))))
    for k in range(1, 20):
        mean, cov = kalman.predict(mean, cov)
        mean, cov = kalman.update(mean, cov, kalman.xyxy_to_cxcywh(np.array(box_at(5 * k))))
    assert abs(mean[4] - 5) < 0.5  # learned the speed: 5 px per step
    predicted, _ = kalman.predict(mean, cov)
    assert abs(predicted[0] - (5 * 20 + 40)) < 3  # centre x of the next box


def test_one_person_walking_keeps_one_id():
    tracker = ByteTracker()
    results = run(tracker, [dets((box_at(10 * i), 0.9)) for i in range(30)])
    ids = {tr.track_id for r in results for tr in r.tracks}
    assert ids == {1}


def test_two_people_side_by_side_keep_their_ids():
    tracker = ByteTracker()
    frames = [dets((box_at(100 + i), 0.9), (box_at(400 - i), 0.85)) for i in range(30)]
    results = run(tracker, frames)
    first = {round(tr.box[0], -2): tr.track_id for tr in results[0].tracks}
    last = {tr.track_id for tr in results[-1].tracks}
    assert len(first) == 2 and last == set(first.values())


def test_short_occlusion_keeps_the_id():
    tracker = ByteTracker(TrackerConfig(grace_seconds=5))
    frames = [dets((box_at(200), 0.9))] * 10 + [dets()] * 20 + [dets((box_at(205), 0.9))] * 5  # hidden 2 s
    results = run(tracker, frames)
    assert results[15].lost and results[15].lost[0].track_id == 1
    assert results[30].refound and results[30].tracks[0].track_id == 1
    assert {tr.track_id for r in results for tr in r.tracks} == {1}


def test_gone_longer_than_grace_is_removed_then_new_id():
    tracker = ByteTracker(TrackerConfig(grace_seconds=2))
    frames = [dets((box_at(200), 0.9))] * 10 + [dets()] * 40 + [dets((box_at(200), 0.9))] * 5  # gone 4 s
    results = run(tracker, frames)
    removed_at = [i for i, r in enumerate(results) if r.removed]
    assert len(removed_at) == 1
    assert results[removed_at[0]].removed[0].last_seen == 0.9  # away since last seen, not since removal
    assert results[-1].tracks[0].track_id == 2


def test_low_confidence_box_keeps_a_half_hidden_person():
    tracker = ByteTracker()
    frames = [dets((box_at(200), 0.9))] * 5 + [dets((box_at(202), 0.3))] * 10
    results = run(tracker, frames)
    assert all(r.tracks and r.tracks[0].track_id == 1 for r in results)
    assert not any(r.lost for r in results)


def test_low_confidence_box_never_starts_a_track():
    tracker = ByteTracker()
    results = run(tracker, [dets((box_at(200), 0.3))] * 10)
    assert not any(r.tracks for r in results)


def test_one_frame_blip_is_not_confirmed():
    tracker = ByteTracker()
    frames = [dets((box_at(100), 0.9))] * 3 + [dets((box_at(100), 0.9), (box_at(600), 0.9))] + [dets((box_at(100), 0.9))] * 3
    results = run(tracker, frames)
    assert {tr.track_id for r in results for tr in r.tracks} == {1}


def test_newcomer_confirmed_on_second_sighting():
    tracker = ByteTracker()
    frames = [dets((box_at(100), 0.9))] * 3 + [dets((box_at(100), 0.9), (box_at(600), 0.9))] * 3
    results = run(tracker, frames)
    assert [tr.track_id for tr in results[3].tracks] == [1]  # first sighting: tentative
    assert len(results[4].new) == 1 and results[4].new[0].track_id == 2


def test_lost_box_waits_where_last_seen():
    tracker = ByteTracker()
    run(tracker, [dets((box_at(10 * i), 0.9)) for i in range(10)])
    last_x = tracker.tracks[0].box[0]
    run(tracker, [dets()] * 10, start_frame=10)
    assert tracker.tracks[0].state == TrackState.LOST
    assert abs(tracker.tracks[0].box[0] - last_x) < 15  # stays put, not gliding 100 px on


# --- Double boxes and lost IDs (Open.md task 3) -------------------------------------------------

# A seated person's body points: nose, eyes, ears, shoulders, elbows, wrists, hips, knees, ankles,
# laid out inside a box at (x, y) of size w x h (fractions of the box).
_POINTS = [(0.5, 0.1), (0.46, 0.08), (0.54, 0.08), (0.42, 0.1), (0.58, 0.1), (0.3, 0.25), (0.7, 0.25),
           (0.25, 0.42), (0.75, 0.42), (0.3, 0.55), (0.7, 0.55), (0.38, 0.6), (0.62, 0.6), (0.4, 0.8),
           (0.6, 0.8), (0.4, 0.97), (0.6, 0.97)]  # fmt: skip


def body(x: float, y: float = 100, w: float = 80, h: float = 200, legs: bool = True) -> np.ndarray:
    k = np.array([[x + fx * w, y + fy * h, 0.9] for fx, fy in _POINTS], np.float32)
    if not legs:
        k[11:, 2] = 0.1  # hips, knees, ankles unseen
    return k


def people(*items: tuple[list[float], float, np.ndarray]) -> Detections:
    """Detections from (box, score, body points) triples."""
    if not items:
        return Detections.empty(with_keypoints=True)
    return Detections(np.array([b for b, _, _ in items], np.float32), np.array([s for _, s, _ in items], np.float32),
                      np.zeros(len(items), np.int64), np.stack([k for _, _, k in items]))  # fmt: skip


def test_two_boxes_with_the_same_body_points_are_one_person():
    whole = box_at(100)  # 80 x 200
    upper = [100, 100, 180, 220]  # the same person's upper body: its points are the whole box's
    points = body(100)
    d = drop_same_person(people((whole, 0.9, points), (upper, 0.7, points.copy())), 0.1)
    assert len(d) == 1 and d.scores[0] == np.float32(0.9)


def test_a_person_behind_inside_a_near_persons_box_is_kept():
    near = [0, 0, 600, 700]  # someone close to the camera
    far = [400, 60, 460, 200]  # someone at the back, entirely inside the near box
    d = drop_same_person(people((near, 0.9, body(0, 0, 600, 700)), (far, 0.8, body(400, 60, 60, 140))), 0.1)
    assert len(d) == 2


def test_two_people_side_by_side_overlapping_are_kept():
    d = drop_same_person(people((box_at(100), 0.9, body(100)), (box_at(150), 0.85, body(150))), 0.1)
    assert len(d) == 2


def test_double_boxes_give_one_id_when_the_rule_is_on():
    frames = [people((box_at(100), 0.9, body(100)), ([100, 100, 180, 220], 0.8, body(100, legs=False)))] * 10
    off = run(ByteTracker(TrackerConfig(same_person_distance=0)), frames)
    on = run(ByteTracker(TrackerConfig(same_person_distance=0.1)), frames)
    assert len({tr.track_id for r in off for tr in r.tracks}) == 2
    assert {tr.track_id for r in on for tr in r.tracks} == {1}


def test_a_box_that_switches_to_the_upper_body_keeps_the_id():
    # The model gives the whole body for 10 pictures, then only the upper body: the boxes overlap
    # too little for the overlap test (IoU 0.19), but the body points are where they were.
    whole = people((box_at(100, h=400), 0.9, body(100, h=400)))
    upper = people(([100, 100, 180, 175], 0.9, body(100, h=400, legs=False)))
    frames = [whole] * 10 + [upper] * 5
    off = run(ByteTracker(TrackerConfig(revive_distance=0)), frames)
    on = run(ByteTracker(TrackerConfig(revive_distance=0.2)), frames)
    assert {tr.track_id for r in off for tr in r.tracks} == {1, 2}
    assert {tr.track_id for r in on for tr in r.tracks} == {1}
    assert not on[10].lost  # never shown as lost


def test_someone_else_near_a_lost_person_gets_a_new_id():
    # Someone near the camera is missed by the model; someone at the back, inside their box, is seen.
    near = people(([0, 0, 300, 600], 0.9, body(0, 0, 300, 600)))
    far = people(([200, 100, 260, 250], 0.9, body(200, 100, 60, 150)))
    frames = [near] * 10 + [far] * 5
    results = run(ByteTracker(TrackerConfig(revive_distance=0.2)), frames)
    assert results[-1].tracks[0].track_id == 2 and results[-1].lost[0].track_id == 1


def test_the_same_points_after_more_than_revive_seconds_get_a_new_id():
    # Gone 2 s, then a box in the very same place: maybe someone else in that chair, so a new ID
    # (the face check decides whether it is the same person).
    whole = people((box_at(100, h=400), 0.9, body(100, h=400)))
    upper = people(([100, 100, 180, 175], 0.9, body(100, h=400, legs=False)))
    frames = [whole] * 10 + [people()] * 20 + [upper] * 5
    results = run(ByteTracker(TrackerConfig(revive_distance=0.2, revive_seconds=1.0)), frames)
    assert results[-1].tracks[0].track_id == 2
