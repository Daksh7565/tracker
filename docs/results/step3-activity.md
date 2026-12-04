# Step 3 results: activity engine

Tested 2026-12-04 on the laptop with `yolo11s-pose` + `yolo11s` detect on the Intel GPU, at 10 fps, on 6 clips. The pose model runs on every frame and the object model on every 2nd frame. Reproduce with `worker\.venv\Scripts\python scripts\run_offline.py`. The annotated videos, timeline images and CSVs land in `outputs/activity/`.

**Summary:**
- On the four clips taken with a camera at desk height, every main person gets the state a human would give.
- On the overhead CCTV clip, the person who sits down at a desk is still labelled working.
- Both kinds of false person from step 2 are now removed: the face on a monitor and the jacket on a chair.
- The full pipeline takes 65–85 ms per frame (median), so it keeps up with 10 fps on the laptop.

"Right" here means my visual check against the annotated video. No hand-labelled ground truth exists, so this is not a scored accuracy.

## Per clip

| Clip | What happens (watched) | What the engine says | Verdict |
|---|---|---|---|
| 8449543 (20 s) | One woman works at a tablet/laptop; the other is on a phone call the whole time | ID 1 working 20.0 s; ID 2 phone 20.0 s | Right |
| 9883925 (56 s) | Man walks in, sits at a monitor, works (seen from behind). A person appears on his screen at 16–27 s | Idle 2.0 s while arriving, then working 53.5 s. The person on the screen is dropped (106 box-frames) | Right |
| 7581202 (14 s, panning) | Two men write on paper at desks with keyboards; a woman works at a monitor; a fourth man walks around with a folder, then stands chatting | IDs 1–3 working 13.5 s; ID 4 idle 12.8 s | Right |
| 3253209 (10 s) | Woman at a desk uses her phone throughout | Phone 9.5 s. One false person on the back of an iMac is dropped | Right |
| 14084529 (36 s, through glass) | Man in front alternates between laptop and writing on paper, mostly working. Two people at the back at screens. Passers-by | ID 1 working 36.3 s. Woman at back (ID 3) working 83%; man at back (ID 2) idle 90%. Passers-by: idle, then away | Main person right; the back two are blurry and can't be judged well |
| 2226585003 (30 s, overhead CCTV) | Man works at the top-right desk, then stands at it; second man walks in, sits at the middle desk, then moves about in his chair. Jacket on a chair | ID 1 working 86%; ID 2 working 23% (idle while walking in and while moving in the chair). The jacket is dropped as a ghost | Mostly right; see limits |

## What the first run got wrong, and the fixes

The first full run used the design exactly as written. Watching it found three problems:

1. **Work objects are missed in many frames.** Through glass, a laptop was detected in only about 1 frame in 5, so the man using it came out 77% idle. **Fix:** desk objects (laptop, keyboard, mouse, monitor) are remembered for 30 s after they were last seen, and need 2 sightings first. Phones are never remembered. After the fix, his idle share went from 77% to 0%.
2. **Walking past a desk counted as working.** With objects remembered, people crossing the room near a desk became "working". **Fix:** a box moving faster than 0.25 box heights per second is idle, unless there is a phone. Seated people measured 0.00–0.15 and walkers 0.17–0.83, so a few slow overhead walking steps are missed; the 3 s dwell absorbs them. The walking man in 7581202 went from 4.7 s of working to 0 s.
3. **The jacket passed the movement test.** On a low-confidence detection, the body points jump around from frame to frame, which looked like movement. **Fix:** movement is measured on the box instead, as the median position now against the median over the track's first second (at least 5 boxes each). A track must move a full box height, or score a median of 0.5 or more over 4 s. If it does neither within 8 s, it is a ghost. Its time is held back and is counted only if it later proves to be a person.

## Known limits

1. **Overhead cameras.** From straight above, monitors are seen from behind or edge-on and are not detected as "tv", so working depends on a laptop being visible. This repeats step 1's advice: mount cameras at an angle.
2. **Standing at someone else's desk counts as working.** The rule says "standing still at a desk = working", and it cannot tell whose desk it is. The planned admin-drawn desk zones (after phase 1) fix this.
3. **A real person who scores low and never moves becomes a ghost.** In 14084529 a person far behind the glass (mean score 0.41) was dropped. This is the cost of removing the jacket. It only hits people the model can barely see, and their time comes back if they later move or become clearer.
4. **Passers-by become "away".** Without face re-ID, someone who walks through counts as a person who left. Step 4 links people who return, and step 4's "Unidentified" bucket covers the rest.
5. **The first seconds are uncertain.** A state needs 3 s to settle (2 s for phone). The first state is dated back to the first sighting, so no time is lost, but a person arriving at a desk can get 1–2 s of the wrong state.
6. **Paper and desks aren't detected.** The COCO object model rarely finds "book" or "dining table", so writing on paper counts as working only at a desk with a laptop, keyboard, mouse or monitor nearby.

## Not tested yet

- A phone used while walking, and a phone lying on the desk (no clip has these).
- Leaving the view and coming back: this needs the laptop-webcam clip for step 4.
- Runs longer than one minute, and a live camera.

## Settings now in `worker/config.yaml`

- **`activity`:**
  - window 3 s, dwell 3 s (phone 2 s);
  - reach 1.5 body scales; phone in hand 0.5, phone at face 0.8;
  - work classes laptop, keyboard, mouse, tv;
  - object memory 30 s; walking speed 0.25.
- **`filters`:**
  - screen classes tv and laptop, at 80% inside;
  - verify: min 1 s, max 8 s, median score 0.5, movement 1.0 box height.

## Code

| File | What it does |
|---|---|
| `worker/vision/activity/features.py` | Body scale, phone in hand or at face, nearest work object within reach, facing away, walking |
| `worker/vision/activity/rules.py` | Phone → idle if walking → working → idle |
| `worker/vision/activity/smoother.py` | Majority over 3 s, dwell, switch dated back to where the new label's run began |
| `worker/vision/activity/timeline.py` | Segments (track, state, start, end) and totals |
| `worker/vision/activity/filters.py` | People-on-screen filter and the person/ghost verifier |
| `worker/vision/activity/memory.py` | Remembers desk objects between detections |
| `worker/vision/pipeline.py` | One frame end to end; holds back a pending track's time until it is verified; away from the last sighting |
| `scripts/run_offline.py` | Video in; annotated video, timeline image, segment CSV, per-frame feature CSV and summary out |

## Tests

`worker/tests/test_activity.py` has 23 tests, all passing; there are 38 in the whole worker suite.

They cover:
- **Rules:** phone in hand beats working; phone at the ear; someone else's phone is ignored; hands at a keyboard; walking past a desk; far from any object; turned away from a laptop in profile; no body points means no vote.
- **Smoother:** one-frame flicker; dating back the first state and later switches; an unclear window.
- **Timeline:** segments and totals.
- **Screen filter:** a person inside a monitor.
- **Ghost check:** confident, still and moving tracks, and box jitter.
- **Object memory:** remembers objects for the right time and never remembers phones.
- **Full pipeline on fake models:** working, then away from the last sighting, with the ghost kept out; and a ghost that later moves keeping its time.
