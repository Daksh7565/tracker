# Step 4 results: face re-ID

Tested 2026-12-04 on the laptop, with YuNet + SFace (OpenCV Zoo) running on the CPU through OpenCV, on top of the step 3 pipeline. Reproduce with:

```powershell
worker\.venv\Scripts\python scripts\download_face_models.py
worker\.venv\Scripts\python scripts\make_leave_return_clip.py samples\pexels-8449543-hd_1920_1080_25fps.mp4 --hide 6 13 --region 0 0 1 1 --out outputs\test-clips\8449543-all-leave.mp4
worker\.venv\Scripts\python scripts\run_offline.py --clips outputs\test-clips\8449543-all-leave.mp4 --out outputs\activity-reid
```

**Summary:**
- In a clip where both people leave for 7 s and come back, each gets her old Person N back, and the 7 s are counted as away.
- With a saved gallery, both are recognised again in a second run ("the next day") within 1–4 s.
- Across 6 clips, 10 different people were never confused with one another. The closest cross-clip cosine was 0.21; the match threshold is 0.363.

**Caveat:** no clip of someone really walking out and back in exists yet. The test hides people by blanking part of the frame, so they come back looking exactly the same. A real return (another angle, light or pose) is harder. The laptop-webcam clip is still needed for that.

## Leave and return

The test clips are made from 8449543 (two women at a desk) with `scripts/make_leave_return_clip.py`. A blank of 7 s is longer than the tracker's 5 s grace period, so each person really becomes away and returns under a new track ID.

| Test | What happens | Result |
|---|---|---|
| Both leave (6–13 s), fresh gallery | Two tracks end and two new ones start; both people are away candidates at once | ID 3 → Person 1 (cosine 0.76), ID 4 → Person 2 (0.91). Each: 12.9 s of state + 7.1 s away = 20 s |
| Front woman leaves (6–13 s), fresh gallery | She returns; the other woman stays in view | ID 3 → her old Person (0.77). The other woman stays one person throughout |
| "Next day": the same clip again, with the gallery saved by a first run | Both are already known | Matched at 1.1 s (0.89) and 4.3 s (0.78), and again after returning (0.92, 0.75). 0 new people |

## No false matches across clips

All 6 step 3 clips were run with one shared gallery, so the people from earlier clips were away candidates in later ones. The clips have different people, so any cross-clip match would be wrong.

| Clip | People identified | Unidentified tracks | Faces found / face checks |
|---|---|---|---|
| 8449543 | 2 new | 0 | 44 / 54 |
| 9883925 (man seen from behind) | 0 | 1 | 0 / 73 |
| 7581202 | 4 new | 0 | 77 / 116 |
| 3253209 | 1 new | 0 | 25 / 25 |
| 14084529 (through glass) | 3 new | 2 (passers-by) | 26 / 110 |
| 2226585003 (overhead CCTV) | 0 | 2 | 0 / 105 |

**0 cross-clip matches.** The best score any new person got against people from other clips was 0.21.

## How the face-quality threshold was set

The first run rejected most faces of the woman on the phone in 8449543. Her face is found every time (130 px wide), but it is out of focus, which pulled her quality just under 0.25. To decide whether blurry faces are safe to use, every face found on 4 clips (11 people, about 330 faces) was compared with every other, with no quality cut-off. These are single face pairs:

| Lower quality in the pair | Same person, cosine ≥ 0.363 | Different people, cosine ≥ 0.363 |
|---|---|---|
| 0.25 and up | 99.6% | 0.42% |
| 0.10–0.25 | 93.5% | 0.15% |
| under 0.10 | 78% | 0.63% |

Faces from 0.10 to 0.25 still separate people well, so the minimum quality is now **0.10**. That took the faces found in 8449543 from 17 to 44 of 54 checks. A decision uses up to 5 faces, the best by quality, and needs a margin over the runner-up, so real decisions should be safer than these single-pair numbers. This is a small sample (11 people), so the threshold should be checked again on the real cameras.

## Bug found by the tests

After the 10 s window, checks slow to once a second. The end-of-window decision waited for the next check, up to 1 s late. It now happens as soon as the window closes.

## Cost

- A face check takes 13–29 ms (median) on the laptop CPU when a head is found, and about 2 ms when the body points show no face.
- Checks run only for tracks that have no identity yet: every 0.3 s in their first 10 s, then once a second.
- The whole pipeline on 8449543 with faces: 66–69 ms per frame (median), still within 10 fps.

## Known limits

1. **No face, no identity.** People who never face the camera (9883925) and people seen from straight above (the CCTV clip) stay Unidentified. Their working/phone/idle time still counts, in the Unidentified bucket. This is the "faces too small or turned away" risk in the architecture. The phase 2 fallback is body and clothing re-ID (OSNet).
2. **Passers-by become people.** Anyone who shows a face for long enough gets a Person N, then counts as away until the session ends.
    - **Decided 2026-12-04:** away counts for at most 30 minutes per absence ("left for the day"). The backend applies this when it adds up time (step 5).
3. **The thresholds come from 11 people.** A real office will have more people in the gallery, and more candidates means more chances of a false match. Check them again on the live cameras before trusting the numbers.
4. **Face data is biometric.**
    - The gallery is kept only in `outputs\` (or wherever `--gallery` points). `.gitignore` excludes `outputs/`, any `gallery*/` folder and `embeddings.npz`.
    - Consent is needed before any live camera.

## Not tested yet

- A real person leaving and returning (needs the laptop-webcam clip).
- Changes in light or glasses, and a gallery built up over several real days.
- More than 10 people in the gallery.

## Settings now in `worker/config.yaml` (`faces:`)

- **Collecting faces:** collect for 10 s, a check every 0.3 s, then once a second; keep the best 5 faces.
- **Accepting a face:** at least 24 px wide, quality at least 0.10.
- **Matching:** decide with 3 faces; match at cosine ≥ 0.363 with a 0.05 margin over the runner-up.
- **Gallery:** up to 10 faces per person.

## Code

| File | What it does |
|---|---|
| `worker/vision/faces/reader.py` | Head crop from the face body points, YuNet, alignment, quality score, SFace fingerprint |
| `worker/vision/faces/gallery.py` | People, their fingerprints and thumbnails; matching with threshold and margin; save and load |
| `worker/vision/faces/identity.py` | Per track: collect faces, match only against people who are away, or create a new person |
| `worker/vision/activity/timeline.py` | `merge_by_person`: per-track time becomes per-person time; away ends when they return |
| `worker/vision/pipeline.py` | Calls the identity manager for verified tracks; decides tracks as they leave |
| `scripts/download_face_models.py` | Downloads and checks the two face models |
| `scripts/make_leave_return_clip.py` | Makes leave-and-return test clips by blanking part of the frame |
| `scripts/run_offline.py` | Now reports per person, saves face thumbnails, and takes `--gallery` and `--no-faces` |

## Tests

`worker/tests/test_faces.py` has 13 tests, all passing; there are 51 in the whole worker suite. They use made-up fingerprints, so they need no models and no face images.

They cover:
- **Gallery:** labels count up and keep the best faces; matching needs the threshold and the margin; save and load.
- **New people:** a new face becomes a new person at the end of the window.
- **Returning:** someone who leaves and returns gets the same person; a returning person is told apart from another away person.
- **Away only:** someone in view can't be matched.
- **No face:** no faces means unidentified; a late first face is decided at once.
- **Ghost check:** unverified tracks never create people; a track that leaves early is decided as it goes.
- **Per-person merge:** away ends when the person returns, and unidentified tracks get no away time.
- **Head crop:** only when the face is towards the camera.
