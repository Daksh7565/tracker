import numpy as np
import pytest

from vision.models.yolo import COCO_NAMES, Letterbox, decode, letterbox, nms


def test_letterbox_1080p_into_640():
    frame = np.zeros((1080, 1920, 3), np.uint8)
    image, lb = letterbox(frame, 640)
    assert image.shape == (640, 640, 3)
    assert lb.ratio == pytest.approx(1 / 3)
    assert (lb.pad_x, lb.pad_y) == (0, 140)
    assert image[0, 0].tolist() == [114, 114, 114]  # padding is grey


def test_nms_drops_overlap_keeps_separate():
    boxes = np.array([[0, 0, 100, 100], [5, 5, 105, 105], [300, 300, 400, 400]], np.float32)
    scores = np.array([0.9, 0.8, 0.7], np.float32)
    assert nms(boxes, scores, 0.5).tolist() == [0, 2]


def _anchor_columns(n_anchors: int, channels: int) -> np.ndarray:
    return np.zeros((1, channels, n_anchors), np.float32)


def test_decode_pose_maps_back_to_frame_pixels():
    lb = Letterbox(ratio=1 / 3, pad_x=0, pad_y=140, frame_w=1920, frame_h=1080)
    raw = _anchor_columns(10, 4 + 1 + 51)
    # One person: centre (320, 320) in the 640 input, 60 x 120 box, score 0.9.
    raw[0, :5, 3] = [320, 320, 60, 120, 0.9]
    kpts = np.zeros((17, 3), np.float32)
    kpts[0] = [320, 290, 0.95]  # nose
    raw[0, 5:, 3] = kpts.ravel()
    dets = decode(raw, lb, 0.25, 0.7, num_classes=1, with_keypoints=True)
    assert len(dets) == 1
    # x: 290..350 -> 870..1050 ; y: (260..380 - 140) * 3 -> 360..720
    np.testing.assert_allclose(dets.boxes[0], [870, 360, 1050, 720], atol=1e-3)
    np.testing.assert_allclose(dets.keypoints[0, 0], [960, 450, 0.95], atol=1e-3)


def test_decode_detect_keeps_only_wanted_classes():
    lb = Letterbox(ratio=1.0, pad_x=0, pad_y=0, frame_w=640, frame_h=640)
    raw = _anchor_columns(10, 4 + 80)
    phone, chair = COCO_NAMES.index("cell phone"), COCO_NAMES.index("chair")
    raw[0, :4, 1] = [100, 100, 20, 40]
    raw[0, 4 + phone, 1] = 0.8
    raw[0, :4, 2] = [400, 400, 80, 80]
    raw[0, 4 + chair, 2] = 0.9
    keep = np.array([phone, COCO_NAMES.index("laptop")])
    dets = decode(raw, lb, 0.25, 0.7, num_classes=80, keep_classes=keep)
    assert dets.class_ids.tolist() == [phone]
    assert dets.scores[0] == pytest.approx(0.8)


def test_decode_nothing_above_threshold():
    lb = Letterbox(ratio=1.0, pad_x=0, pad_y=0, frame_w=640, frame_h=640)
    dets = decode(_anchor_columns(10, 56), lb, 0.25, 0.7, num_classes=1, with_keypoints=True)
    assert len(dets) == 0
    assert dets.keypoints.shape == (0, 17, 3)
