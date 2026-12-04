import numpy as np

from vision.models.yolo import Detections
from vision.tracking import ByteTracker, TrackerConfig, TrackState
from vision.tracking import kalman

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
