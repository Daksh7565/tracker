"""YOLO11 detection and pose models exported to ONNX, with our own pre/post-processing.

Raw ONNX outputs (Ultralytics export, no NMS inside):
    detect: (1, 4 + 80, A)       cx, cy, w, h, then one score per COCO class
    pose:   (1, 4 + 1 + 51, A)   cx, cy, w, h, person score, then 17 x (x, y, visibility)
All values are in input-image pixels (e.g. 640 x 640), scores already passed through sigmoid.
A = number of anchor points (8400 at 640 x 640).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .runtime import OnnxModel

COCO_NAMES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog",
    "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite",
    "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle",
    "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich",
    "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote",
    "keyboard", "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book",
    "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush",
)  # fmt: skip

NUM_KEYPOINTS = 17
MAX_CANDIDATES = 300  # strongest boxes kept before NMS
_CLASS_OFFSET = 7680.0  # shifts boxes per class so one NMS pass never merges different classes


@dataclass
class Detections:
    """Results for one frame, in original-frame pixels."""

    boxes: np.ndarray  # (N, 4) float32: x1, y1, x2, y2
    scores: np.ndarray  # (N,) float32
    class_ids: np.ndarray  # (N,) int64
    keypoints: np.ndarray | None = None  # (N, 17, 3) float32: x, y, visibility (pose only)

    def __len__(self) -> int:
        return len(self.scores)

    def select(self, mask: np.ndarray) -> Detections:
        kpts = None if self.keypoints is None else self.keypoints[mask]
        return Detections(self.boxes[mask], self.scores[mask], self.class_ids[mask], kpts)

    @classmethod
    def empty(cls, with_keypoints: bool = False) -> Detections:
        kpts = np.zeros((0, NUM_KEYPOINTS, 3), np.float32) if with_keypoints else None
        return cls(np.zeros((0, 4), np.float32), np.zeros(0, np.float32), np.zeros(0, np.int64), kpts)


@dataclass
class Letterbox:
    """How a frame was scaled and padded into the square model input."""

    ratio: float
    pad_x: int
    pad_y: int
    frame_w: int
    frame_h: int


def letterbox(frame: np.ndarray, size: int) -> tuple[np.ndarray, Letterbox]:
    """Resize keeping aspect ratio, then pad to size x size with grey (as Ultralytics does)."""
    h, w = frame.shape[:2]
    r = min(size / h, size / w)
    new_w, new_h = int(round(w * r)), int(round(h * r))
    dw, dh = (size - new_w) / 2, (size - new_h) / 2
    if (new_w, new_h) != (w, h):
        frame = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    padded = cv2.copyMakeBorder(frame, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(114, 114, 114))
    return padded, Letterbox(r, left, top, w, h)


def to_blob(image_bgr: np.ndarray) -> np.ndarray:
    """BGR uint8 HWC -> RGB float32 NCHW in 0..1."""
    rgb = image_bgr[:, :, ::-1].transpose(2, 0, 1)
    return np.ascontiguousarray(rgb[None], dtype=np.float32) / 255.0


def nms(boxes: np.ndarray, scores: np.ndarray, iou_threshold: float) -> np.ndarray:
    """Greedy non-maximum suppression. Returns indices to keep, best score first."""
    x1, y1, x2, y2 = boxes.T
    areas = (x2 - x1).clip(0) * (y2 - y1).clip(0)
    order = scores.argsort()[::-1]
    keep = []
    while order.size:
        i = order[0]
        keep.append(i)
        rest = order[1:]
        iw = (np.minimum(x2[i], x2[rest]) - np.maximum(x1[i], x1[rest])).clip(0)
        ih = (np.minimum(y2[i], y2[rest]) - np.maximum(y1[i], y1[rest])).clip(0)
        inter = iw * ih
        iou = inter / (areas[i] + areas[rest] - inter + 1e-9)
        order = rest[iou <= iou_threshold]
    return np.asarray(keep, dtype=np.int64)


def decode(
    raw: np.ndarray,
    lb: Letterbox,
    min_confidence: float,
    nms_iou: float,
    num_classes: int,
    keep_classes: np.ndarray | None = None,
    with_keypoints: bool = False,
) -> Detections:
    """Raw model output -> filtered, de-duplicated detections in frame pixels."""
    pred = raw[0].T  # (A, channels)
    class_scores = pred[:, 4 : 4 + num_classes]
    if num_classes == 1:
        scores = class_scores[:, 0]
        class_ids = np.zeros(len(pred), np.int64)
    else:
        if keep_classes is not None:
            class_scores = class_scores[:, keep_classes]
        best = class_scores.argmax(1)
        scores = class_scores[np.arange(len(pred)), best]
        class_ids = keep_classes[best] if keep_classes is not None else best

    mask = scores >= min_confidence
    if not mask.any():
        return Detections.empty(with_keypoints)
    pred, scores, class_ids = pred[mask], scores[mask], class_ids[mask]
    if len(scores) > MAX_CANDIDATES:
        top = np.argpartition(-scores, MAX_CANDIDATES)[:MAX_CANDIDATES]
        pred, scores, class_ids = pred[top], scores[top], class_ids[top]

    cx, cy, bw, bh = pred[:, 0], pred[:, 1], pred[:, 2], pred[:, 3]
    boxes = np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], axis=1)
    keep = nms(boxes + (class_ids * _CLASS_OFFSET)[:, None], scores, nms_iou)
    boxes, scores, class_ids, pred = boxes[keep], scores[keep], class_ids[keep], pred[keep]

    # Undo the letterbox: remove padding, scale back, clip to the frame.
    boxes[:, [0, 2]] = ((boxes[:, [0, 2]] - lb.pad_x) / lb.ratio).clip(0, lb.frame_w)
    boxes[:, [1, 3]] = ((boxes[:, [1, 3]] - lb.pad_y) / lb.ratio).clip(0, lb.frame_h)

    keypoints = None
    if with_keypoints:
        keypoints = pred[:, 4 + num_classes :].reshape(-1, NUM_KEYPOINTS, 3).copy()
        keypoints[:, :, 0] = ((keypoints[:, :, 0] - lb.pad_x) / lb.ratio).clip(0, lb.frame_w)
        keypoints[:, :, 1] = ((keypoints[:, :, 1] - lb.pad_y) / lb.ratio).clip(0, lb.frame_h)

    return Detections(
        boxes.astype(np.float32), scores.astype(np.float32), class_ids.astype(np.int64),
        None if keypoints is None else keypoints.astype(np.float32),
    )  # fmt: skip


class _YoloBase:
    num_classes: int
    with_keypoints: bool

    def __init__(self, path: str | Path, backend: str = "auto", min_confidence: float = 0.25, nms_iou: float = 0.7):
        self.model = OnnxModel(path, backend)
        self.size = int(self.model.input_shape[-1])
        self.min_confidence = min_confidence
        self.nms_iou = nms_iou
        self.keep_classes: np.ndarray | None = None

    @property
    def backend(self) -> str:
        return self.model.backend

    # The three stages are public so the benchmark can time each one.
    def preprocess(self, frame: np.ndarray) -> tuple[np.ndarray, Letterbox]:
        image, lb = letterbox(frame, self.size)
        return to_blob(image), lb

    def infer(self, blob: np.ndarray) -> np.ndarray:
        return self.model(blob)

    def postprocess(self, raw: np.ndarray, lb: Letterbox) -> Detections:
        return decode(
            raw, lb, self.min_confidence, self.nms_iou, self.num_classes,
            self.keep_classes, self.with_keypoints,
        )  # fmt: skip

    def __call__(self, frame: np.ndarray) -> Detections:
        blob, lb = self.preprocess(frame)
        return self.postprocess(self.infer(blob), lb)


class YoloPose(_YoloBase):
    """People with 17 COCO body points each."""

    num_classes = 1
    with_keypoints = True


class YoloDetect(_YoloBase):
    """COCO objects, optionally limited to the classes we care about."""

    num_classes = 80
    with_keypoints = False

    def __init__(
        self,
        path: str | Path,
        backend: str = "auto",
        min_confidence: float = 0.25,
        nms_iou: float = 0.7,
        classes: list[str] | None = None,
    ):
        super().__init__(path, backend, min_confidence, nms_iou)
        if classes:
            unknown = [c for c in classes if c not in COCO_NAMES]
            if unknown:
                raise ValueError(f"not COCO class names: {unknown}")
            self.keep_classes = np.array([COCO_NAMES.index(c) for c in classes], np.int64)
