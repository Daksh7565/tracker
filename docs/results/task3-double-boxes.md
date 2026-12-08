# Task 3 results: two boxes on one person

Built and measured on the laptop, 2026-12-08 ([Open.md](../../Open.md), task 3). Worker version 0.9.2.

**Summary:**
- **The cause:** the body model sometimes gives one person two boxes, typically one around the whole body and one around the upper body. They overlap too little for the model's own duplicate check, so each got its own ID: two boxes on the Live page, and two people in "In view".
- **The fix:** two boxes are the same person when their **body points** coincide (head, shoulders, arms in the same place). The less confident box is dropped before tracking. Box overlap alone can't decide this, because a person at the back of the room can sit entirely inside the box of someone near the camera.
- **A second fix it needed:** once the double box is gone, the model's one box sometimes switches between the whole body and the upper body from one picture to the next. That used to start a new ID too. Now a new box whose body points sit where a just-lost person's were, less than 1 s ago, takes that person's ID back.
- **The preview no longer draws grey "lost" boxes.** They looked like a second box on whoever stood nearby. The person stays in "In view", marked "out of sight".
- **Measured on 10 clips (`s` model, 10 pictures a second):**
  - pictures showing two boxes on one person: **80 → 0**;
  - IDs: **43 → 40**; at uneven phone-like gaps, **45 → 40**.
- **Checked by eye:** every box the new rules dropped and every ID they handed back was looked at in a picture: all were the same person. See below for how close two real people came.
- **Not tested:** a live camera or phone camera (only video files), and the chair headrest case (no clip yet).

## How it was measured

[scripts/measure_duplicates.py](../../scripts/measure_duplicates.py) runs the body model once over every clip in `samples/` and `sample video/` at 10 pictures a second, and keeps the results. It then replays the tracker at three rates: 10 a second, 5 a second, and uneven gaps of 0.1–0.4 s like a phone camera. It counts, per clip:

| Count | Meaning |
|---|---|
| IDs | People the tracker confirmed. Fewer, with the same people on screen, means fewer duplicates and fewer lost IDs |
| Doubles | Pictures where two shown boxes are the same person by body points. This uses the same test as the fix, so it can't judge the fix on its own: the pictures below do |
| Nested | Pictures where one shown box lies mostly inside another. A separate check: it also counts real people behind others |
| Switches | A new ID within 0.75 box heights of a lost one. Often the same person, but in a busy room it can be someone else |
| Grey on someone | Pictures where a lost (grey) box overlaps a shown one |

The pictures it writes to `outputs/duplicates/` (never committed: the clips show identifiable people) are what decided the thresholds:
- `pairs-*.jpg`: pairs of overlapping boxes in one picture, across the range of body-point distances;
- `dropped-*.jpg`: every kind of box the rule removed, beside the box it kept;
- `revives-*.jpg`: every ID handed back by body points.

To run it again (about 2 minutes for `s` the first time, seconds after that):

```powershell
cd "C:\Users\Dell\Desktop\Project\Computer vision"
worker\.venv\Scripts\python scripts\measure_duplicates.py
worker\.venv\Scripts\python scripts\measure_duplicates.py --size m
```

## What the measurement showed

**1. One person, two boxes, with the same body points.** Over all pairs of overlapping boxes in one picture (`s` model, 2,853 pairs), the median distance between shared body points, as a share of the smaller box's height:

| Distance | Pairs (3+ shared points) | What they were, by eye |
|---|---|---|
| under 0.05 | 910 | The same person: whole body and upper body, or a box stretched over a desk |
| 0.05–0.10 | 132 | The same person |
| 0.10–0.15 | 31 | The same person, mostly at low confidence |
| 0.15–0.25 | 134 | Mixed. **The closest two real people: 0.155**, a couple walking side by side, overlapping |
| 0.25 and more | 1,453 | Different people |

The cut is at **0.1**, with a margin to the closest real pair. The `m` model gave the same picture (799 pairs under 0.05, 4 between 0.10 and 0.15).

**2. The same person's box switching size.** With the duplicates gone, one box remains, and the model sometimes moves it between the whole body and the upper body. The two overlap too little for the tracker's overlap test, so the person was lost and got a new ID.
- The first idea was to hand a lost ID to any box of about the right size within 0.75 box heights. In the busy overhead clip (1289002194) it gave IDs to the wrong people: for example, a man walking past took the ID of a woman still standing there, who had been missed for 1.4 s. A wrong ID is worse than an extra one, because the face check attaches a "Person N" name to the ID.
- **Body points tell most of these apart.** Of the 27 IDs handed back that way:
  - a box that switched size on a still person: 0.03–0.16 (8 cases);
  - a man walking behind a monitor, the same person: 0.23 and 0.38;
  - the wrong people: **0.33 or more** (12 cases);
  - 5 cases through blurred glass, at 0.53–0.73. They would mean moving half a body height in 0.2 s, faster than walking, so they're probably wrong too.
- So the rule is: the new box's body points within **0.2** of where the lost person's were, lost at most **1 s** ago. It takes only the clear cases. The walking man still gets a new ID, as before, which is the cheaper mistake. After 1 s, the place may belong to someone else (someone sitting in the same chair), so it's a new ID and the face check decides, as before.

**3. Not the cause: the tracker's guess per picture.** [Open.md](../../Open.md) suspected that the tracker loses people who move, because its guess moves once per picture, not per second. The measurement found only 3–5 such cases over all clips, at every rate, and some of them were different people. So that wasn't changed.

## What changed

**Worker** (version 0.9.2):
- [worker/vision/tracking/dedupe.py](../../worker/vision/tracking/dedupe.py) (new): the body-point test. Two boxes are the same person when at least 3 body points are seen in both, the boxes overlap (at least 30% of the smaller one), and the median distance between the points is under a threshold × the smaller box's height.
- [worker/vision/tracking/bytetrack.py](../../worker/vision/tracking/bytetrack.py):
  - drops double boxes before matching;
  - after the overlap passes, matches leftover boxes to tracks lost under `revive_seconds` ago, by body points;
  - reports which tracks kept their ID that way (`TrackerResult.revived`).
- [worker/vision/draw.py](../../worker/vision/draw.py): the preview leaves out lost people.
- [worker/config.yaml](../../worker/config.yaml), `tracker` section: `same_person_distance: 0.1`, `revive_distance: 0.2`, `revive_seconds: 1`. Setting a distance to 0 turns that rule off.

**Scripts:** [scripts/measure_duplicates.py](../../scripts/measure_duplicates.py) (new), described above.

## Results

Totals over the 10 clips. "Before" is with both rules off; "both" is what the worker now does.

**`s` model** (the laptop):

| Rate | Variant | IDs | Doubles | Nested | Switches | Grey on someone | IDs kept by body points |
|---|---|---|---|---|---|---|---|
| 10/s | before | 43 | 80 | 195 | 3 | 76 | 0 |
| 10/s | double-box rule only | 41 | 0 | 111 | 3 | 33 | 0 |
| 10/s | **both** | **40** | **0** | **117** | **3** | **20** | **7** |
| 5/s | before | 44 | 38 | 94 | 3 | 21 | 0 |
| 5/s | **both** | **41** | **0** | **55** | **4** | **16** | **8** |
| uneven | before | 45 | 39 | 87 | 5 | 46 | 0 |
| uneven | **both** | **40** | **0** | **49** | **4** | **16** | **8** |

**`m` model** (Colab):

| Rate | Variant | IDs | Doubles | Nested | Switches | Grey on someone | IDs kept by body points |
|---|---|---|---|---|---|---|---|
| 10/s | before | 41 | 35 | 147 | 5 | 80 | 0 |
| 10/s | **both** | **39** | **0** | **109** | **5** | **74** | **6** |
| 5/s | before | 38 | 11 | 64 | 5 | 46 | 0 |
| 5/s | **both** | **37** | **0** | **43** | **5** | **42** | **4** |
| uneven | before | 37 | 11 | 51 | 3 | 37 | 0 |
| uneven | **both** | **36** | **0** | **41** | **3** | **37** | **4** |

Notes:
- **The `m` model makes fewer double boxes** than `s` (35 pictures against 80).
- **The nested boxes left are real people**, checked by eye: a person in a photo on a monitor (clip 9883925; the full worker removes it with its screen check), and a man leaning over two seated colleagues (clip 6773475). That second case is the one in your Live screenshot, where ID 2 sat inside your own box.
- **The revive rule alone does almost nothing** (0–1 IDs). It matters once the double box is gone, because then the one box that's left sometimes switches size.
- **Grey boxes** still overlap people, but the preview no longer draws them.

## The full worker on the clips with double boxes

[scripts/run_offline.py](../../scripts/run_offline.py) runs everything the worker runs (both models, the screen check, the tracker, activity rules and faces) at 10 pictures a second, `s` models on the laptop GPU. Before is a copy of the config with both rules off.

| Clip | Before | After |
|---|---|---|
| 6773475 (seated man with a double box) | **4 people** named: Person 4 was the seated man again, his 4.2 s of working counted twice | **3 people**, the double count gone |
| 8201293 (man with a headset) | 2 named, 2 unnamed tracks with 11.7 s idle | 2 named, 1 unnamed track with 7.9 s idle |
| 1289002194 (busy overhead room) | 11 unnamed tracks | 10 |
| 2226585003 (overhead "CAM 1") | 2 unnamed tracks | the same |

This matches what you saw on 2026-12-07: "In view" listed 4 people for 3, because one man had two boxes.

## Tests

- **Worker: 86 pass** (78 before):
  - 7 new in [worker/tests/test_tracking.py](../../worker/tests/test_tracking.py): the two kinds of the same person, a person at the back inside a near person's box kept, two people side by side kept, one ID with the rule on, a box switching to the upper body keeping its ID, someone else near a lost person getting a new ID, and no hand-back after more than `revive_seconds`;
  - 1 new in [worker/tests/test_service.py](../../worker/tests/test_service.py): the preview leaves out lost people.
- **Lint:** no new findings in the changed files.

## Not tested, and limits

- **Only video files.** No live camera or phone camera. The thresholds come from 10 stock clips; your office may differ. The script measures any clip you add to `sample video/`.
- **One person's box can still change size** between whole body and upper body. It keeps the same ID now, but on the Live page the box visibly grows and shrinks.
- **The chair headrest** counted as a person (the other half of task 3) isn't addressed: there's no clip of it yet.
- **The phone call labelled "working"** (Open.md, seen 2026-12-07) is a different problem: the phone was hidden by the hand, so the object model didn't see it.
