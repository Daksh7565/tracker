# Step 6 results: worker service and Colab

Built and tested on the laptop 2026-12-04, then run on a Colab T4 on 2026-12-05.
- **On the laptop:** the worker used the Intel GPU through OpenVINO with the `s` models.
- **On Colab:** the worker used the T4 with the `m` models and read the videos from Google Drive.
- **Both times** the backend ran on the laptop against Neon `dev`. Colab reached it through a free Cloudflare quick tunnel.

**Summary:**
- The worker is now a service, started with `python -m service`. It connects out to the backend and waits for a camera to start. It handles stop and switch, heartbeats, buffering while offline, and reconnecting.
- **Step 6's "done when" is met.** With the worker on Colab, Start and Stop through the API worked end to end. The two people were recognised from the faces saved in an earlier session, and every second went to the right person.
- The Colab run showed **8.3 frames a second instead of 10**. That was a bug in the new reader, not the hardware, and it is fixed (see "Bugs found and fixed"). The fix is tested on the laptop but not yet on Colab.
- 63 worker tests (12 of them new) and the 33 backend tests pass.

## On Colab (T4)

The notebook is `notebooks/colab_worker.ipynb`. The camera was controlled from the laptop with `scripts/control.py`.

| # | What was done | What happened |
|---|---|---|
| 1 | Start the worker cell | Models ready in 1.1 s (`ort-cuda`, `yolo11m`). Connected to the backend through the tunnel |
| 2 | Start Desk A (clip 8449543) without `--loop` | The video was read from Drive. The session ended as `video_ended` after 20 s. Person 1 working 0:20, Person 2 phone 0:20: the same as on the laptop and offline |
| 3 | Start Desk A with `--loop`, then Stop after 2 min 37 s | The video replayed, and the session ended as `stopped`. Both people were recognised from run 2: nobody new was created and nothing went to Unidentified. The day's totals became Person 1 working 2:57 and Person 2 phone 2:57 (0:20 + 2:37) |

| Measure on Colab | Value |
|---|---|
| Frames processed per second | 8.3 (the reader bug; 10 expected after the fix) |
| GPU memory | 0.7 of 15 GB: the GPU runtime plus the two YOLO11m models, about 80 MB each |
| System memory | 2.5 of 12.7 GB, about 1 GB of it Colab itself |

The YOLO models run on the GPU. The worker refuses to start if ONNX Runtime falls back to the CPU, so `ort-cuda` in the log can be trusted. Some work stays on Colab's CPU by design:
- reading and decoding the video;
- the two small face models (Colab's OpenCV has no GPU support);
- the tracker and the activity rules;
- the preview JPEG.

Two setup slips on the first try were each caught with a clear message: an empty backend address, and a wrong `WORKER_TOKEN` (the backend refused it with HTTP 403, and the worker kept retrying every 30 s until it was fixed).

## On the laptop

The cameras were added and controlled with `scripts/control.py`, through the same API the dashboard will use.

| # | What was done | What happened |
|---|---|---|
| 1 | Start a camera whose video file does not exist | The session ended as `error` with "video not found: …", which `control.py sessions` shows |
| 2 | Desk A (clip 8449543), played once | The session ended as `video_ended` at 19.9 s. Person 1 working 0:20, Person 2 phone 0:20: the same as the offline step 3 result |
| 3 | Desk A again, with `--loop` | Both women were recognised from the gallery the backend sent at Start (similarity 0.95 and 0.74). Nobody new was created |
| 4 | Switch to Desk B (clip 3253209) | Desk A ended as `switched`. The man became a new Person 3 (closest known face: 0.24) |
| 5 | Kill the backend during Desk B, then start it again | The worker retried after 1, 2, 4, 8 and 16 s, reconnected, and carried on with the same session. After Stop: Person 3 phone 1:09, nothing Unidentified |
| 6 | Watch `/ws/live` like a browser for 15 s | Live state arrived 107 ms after the worker made it (median). 52 preview frames came through, about 3.5 a second |

A saved preview frame shows "Person 1 working" in green and "Person 2 phone" in red, 32 KB at 640 px wide. It is in `outputs/step6/preview.jpg`, which is never committed.

After the laptop test, all three test cameras were removed with `purge-camera` (6 segments, 3 people with their fingerprints), and the test admin was deleted. The Colab run's data (Desk A, Person 1 and Person 2) is still in Neon `dev`, under your own admin login.

## Speed

| Measure | Laptop (Intel GPU, `s`) | Colab (T4, `m`) |
|---|---|---|
| Frames processed per second, before the fix | 8.4 | 8.3 |
| Preview frames per second reaching a browser | about 3.5 | not measured |
| Live state delay, worker → backend → browser | 107 ms median, all on the laptop | not measured |

**Both 8.4 and 8.3 came from the reader bug below, not from the hardware.** The reader handed out every 3rd frame of these 25 fps videos, 8.3 a second, and both machines kept up with it. That also capped previews at about 4 a second.

The real headroom comes from the earlier tests:
- step 4: the whole pipeline with the `m` models took 41.8 ms a frame on the T4, about 24 a second;
- step 1: the laptop's Intel GPU ran the `s` models alone at about 16 a second.

So 10 frames a second should now hold on Colab. **That is untested until the next Colab run.** On the laptop, the faces and the rest of the pipeline also need time, so 10 a second there is not certain either.

## Bugs found and fixed

**1. The live reader processed 8.3 frames a second instead of 10** (found on Colab).
- The offline reader (`vision/video.py`) keeps a steady schedule, so it takes frames 0.12 and 0.08 s apart from a 25 fps video and gets exactly 10 a second.
- The new live reader counted from the last frame it took instead, which picks every 3rd frame (0.12 s apart).
- It now keeps the same steady schedule as the offline reader (`worker/service/source.py`). A new test checks a 25 fps clip gives frames at 0, 0.12, 0.20, 0.32 … and 20 in 2 seconds.
- Times and totals were never wrong, because they come from the video's own time. Only the number of frames looked at changed.

**2. A resumed session could be ended by mistake after a long backend outage** (found on the laptop).
- After a backend restart, the session's last heartbeat is read from the database.
- A worker that reconnected and resumed was not counted as alive until its first heartbeat, up to 5 s later.
- If the backend had been down for more than a minute, the watchdog could end the session as `worker_lost` in that gap.

It did not happen in laptop test 5, because the backend was down for less than a minute. The resume now counts as a heartbeat (`backend/app/hub.py`). The 33 backend tests pass after the change.

## How the service works

Three threads, as planned in ARCHITECTURE section 4:

| Part | File | Does |
|---|---|---|
| Reader | `worker/service/source.py` | Plays the video at real speed and keeps only the newest frame. Video time is frame number ÷ fps. With `loop`, the time keeps counting up across replays |
| Pipeline | `worker/service/runner.py` | Runs steps 1–4 on the newest frame. Sends segment changes and people at once, live state once a second, and a preview frame every 0.2 s |
| Sender | `worker/service/client.py` | One connection to the backend (asyncio). Sends `hello`, heartbeats every 5 s, then everything queued. On a drop it retries after 1, 2, 4 … up to 30 s |
| Rules | `worker/service/mapper.py` | Turns track changes and face decisions into the backend's segment messages, with the same rules as step 4 (below) |
| Buffer | `worker/service/outbox.py` | Keeps person and segment messages until the backend acks them, and re-sends them in order after a reconnect. Holds up to 100,000; past that it drops the oldest and logs it |

The rules in `mapper.py`:
- One backend segment for each track segment. The worker makes its ID, so re-sending is safe.
- A track with no face decision yet is Unidentified and gets no away time.
- When a track is identified, its segments are sent again with the person filled in, and the time moves to that person. The person message goes first, so the backend knows the person before their segments arrive.
- A person who comes back under a new track: their open away segment ends where the new track began.

Live state and preview frames made while offline are dropped, not buffered. They are only useful live.

## Choices made

| Choice | Why |
|---|---|
| **Colab reaches the laptop's backend through a Cloudflare quick tunnel** (decided 2026-12-05, option B) | Nothing to set up on Render before step 9. The laptop must stay on, and the address changes each time the tunnel restarts |
| A camera's file path, if it is not absolute, is looked up in the worker's `VIDEO_DIR` | The same camera works on the laptop (`samples\`) and on Colab (a Drive folder) |
| Model size `auto` means `m` on an NVIDIA GPU, else `s` | `m` fits easily in the time on a T4 (41.8 ms a frame). On the laptop's Intel GPU `m` runs at about 5 a second and `s` at about 16 (step 1) |
| The models are loaded once when the worker starts, not at each Start | Start and switch don't wait for model loading |
| The worker keeps the session ID in its `hello` until `video_ended` or `error` has been saved | After a reconnect, the backend can still close the session properly |
| Starting while a session runs stops the old one first, inside the worker too | Never two pipelines at once |
| The Colab notebook reads `WORKER_TOKEN` from Colab Secrets | It never appears in the notebook, its output or the command line |
| The notebook can keep the model files in Drive (`MyDrive/tracker-weights`) | The next run skips the export, which takes a few minutes. They are public models, not personal data |

## Tests

12 new tests in `worker/tests/test_service.py`:
- **Segments (5):**
  - state changes become segments;
  - an unidentified track gets no away time until it is identified;
  - late identification moves all of the track's time;
  - a returning person's away ends where the new track began;
  - a switch time can never go before the open segment's start.
- **Buffer (2):** messages are kept until acked and re-sent in order; each kept message gets a `msg_id`.
- **Gallery (1):** fingerprints survive the trip to the backend and back. People with no fingerprints are skipped.
- **Reader (4):**
  - a clip plays at real speed and then ends;
  - a 25 fps clip gives 10 frames a second;
  - with `loop`, the time keeps counting up;
  - a missing file fails at once; relative paths are looked up in `VIDEO_DIR`.

## Known limits and not tested yet

1. **The reader fix is untested on Colab.** It needs a push and another run (expect `status` to show about 10 fps).
2. **Long Colab sessions are untested.** Free Colab stops a notebook after about 90 minutes without anyone touching the page, and after 12 hours at most. The backend then ends the session as `worker_lost` within a minute, keeping the time recorded so far.
3. **RTSP is untested.** The reader has a live mode for RTSP (newest frame, clock time), but no camera has been tried. That is phase 2.
4. **Real leave-and-return is still unchecked.** The laptop webcam clip from step 4 (someone really walking out and back in) is still to come.

## Code

| File | What it does |
|---|---|
| `worker/service/__main__.py` | `python -m service [--backend-url --video-dir --size --runtime --worker-id --config --no-faces]` |
| `worker/service/settings.py` | Reads `worker/.env`, then the environment, then the command line |
| `worker/service/client.py` | The connection: hello, heartbeats, start and stop, acks, reconnecting |
| `worker/service/runner.py` | Loads the models; one session per camera Start |
| `worker/service/source.py` | The real-speed reader |
| `worker/service/mapper.py` | Segment and person messages; fingerprints and thumbnails on the wire |
| `worker/service/outbox.py` | The buffer of unacked messages |
| `worker/vision/draw.py` | `draw_preview`: the small labelled frame for the live view |
| `scripts/control.py` | Command-line control until the dashboard exists: status, cameras, add, start, stop, sessions, people |
| `notebooks/colab_worker.ipynb` | Installs and runs the worker on a Colab GPU, with videos from Drive |
