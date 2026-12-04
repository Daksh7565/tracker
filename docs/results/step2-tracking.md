# Step 2 results: tracker

Tested 2026-12-04 on the laptop: `yolo11s-pose` on the Intel GPU (40–53 ms per frame), ByteTrack at 10 fps, 6 clips. Reproduce with `worker\.venv\Scripts\python scripts\run_tracking.py`; the annotated videos land in `outputs/track/`.

**Summary:** the real people keep their IDs for the whole of every clip, through drop-outs of up to 4.3 s and one crossing, with no ID swaps seen. Two kinds of false "person" appear (a face on a monitor, a jacket on a chair); they are filtered in step 3, not in the tracker.

## Per clip

| Clip | Real people | IDs given | Real people kept one ID throughout | Notes |
|---|---|---|---|---|
| 8449543 (phone call, 20 s) | 2 | 2 | yes, never lost | |
| 7581202 (writing, panning camera, 14 s) | 4 visible | 4 | yes, never lost | |
| 9883925 (man at monitor, 56 s) | 1 | 2 | yes; kept ID 1 while sitting down | ID 2 = a person shown **on his monitor** (16–27 s) |
| 14084529 (through glass, 36 s) | 3 + passers-by | 7 | yes, 3 main people for all 36 s | Short IDs are real people walking in the background |
| 2226585003 (overhead CCTV, 30 s) | 2 | 4 | yes; dropped out 0.2–1.6 s several times and came back with the same ID | ID 3 = **a jacket on an office chair**; ID 4 = a duplicate box at the end |
| 1289002194 (wide overhead office, 23 s) | many | 12 | — | Crowd walking through; not checked person by person |

**ID switches:** none seen among the main people. For the CCTV clip this was checked frame by frame at 1 frame per second, including when the two men pass close to each other at about 20 s. For the other clips it is based on the IDs staying the same for the whole clip. This is a visual check, not a scored benchmark: we have no hand-labelled ground truth.

## What we learned

1. **People on screens get tracked.** A face or figure on a monitor is a "person" to the model. **Fix in step 3:** drop people whose box lies mostly inside a detected monitor or laptop.
2. **Objects shaped like a seated person get tracked.** The jacket scored 0.25–0.38 most of the time. It passed 0.5 just long enough to get an ID, then ByteTrack's low-confidence pass kept it alive.
    - We did not tighten the tracker. That would also mark a real person half-hidden behind a monitor as away.
    - **Fix in step 3:** treat a track as a ghost when its scores stay low and its body points never move.
3. **Some people are invisible to the model from straight above.** A man walking while on the phone scored 0.13–0.26 for his first 1.5 s, too low to track. This is one more reason to mount cameras at an angle (see step 1).
4. **The new-track bar was lowered from 0.6 to 0.5.** It made no difference on these clips, and it lets low-quality cameras start tracks sooner.

## Settings now in `worker/config.yaml`

`high_confidence 0.5`, `low_confidence 0.1`, `new_track_confidence 0.5`, `min_match_iou 0.2`, `low_match_iou 0.5`, `tentative_match_iou 0.3`, `confirm_hits 2`, `grace_seconds 5`. The pose model's `min_confidence` is now 0.1, so the tracker's second pass gets its low-confidence boxes.

## Tests

`worker/tests/test_tracking.py` has 10 tests, all passing. They cover a Kalman filter learning speed, one walker, two people side by side, a 2 s occlusion, removal after the grace period (away counted from the last sighting), a half-hidden person kept by low-confidence boxes, low boxes never starting a track, one-frame blips, newcomer confirmation, and lost boxes waiting in place.
