# Step 6 results: worker service and Colab

Built and tested on the laptop 2026-12-04. The worker used the Intel GPU through OpenVINO with the `s` models. The backend ran on the laptop against Neon `dev`.

**Summary:**
- The worker is now a service, started with `python -m service`. It connects out to the backend and waits for a camera to start. It handles stop and switch, heartbeats, buffering while offline, and reconnecting.
- On the laptop, start, stop and switch through the API worked end to end with the real models. That includes killing and restarting the backend in the middle of a session.
- 62 worker tests (11 of them new) and the 33 backend tests pass.
- **The Colab part is written but not run yet.** The notebook is `notebooks/colab_worker.ipynb`. To run it, the backend must be reachable from the internet (see "Open question" below). Until then, step 6's "done when" (the worker on Colab) is still open.

## End-to-end test on the laptop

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

After the test, all three test cameras were removed with `purge-camera` (6 segments, 3 people with their fingerprints), and the test admin was deleted. **Neon `dev` holds empty tables again.**

## Speed

| Measure | Value |
|---|---|
| Frames processed per second, laptop (Intel GPU, `s` models, faces on) | 8.4 (the target is 10) |
| Preview frames per second reaching a browser, laptop | about 3.5 (the target is 5) |
| Live state delay, worker → backend → browser, all on the laptop | 107 ms median |

The laptop is the limit here: the pipeline itself can't go faster. In step 4 the `m` models took 41.8 ms a frame on a Colab T4, so 10 frames a second and 5 previews a second should hold there. **That is an estimate until the notebook runs.**

## Bug found and fixed

**A resumed session could be ended by mistake after a long backend outage.**
- After a backend restart, the session's last heartbeat is read from the database.
- A worker that reconnected and resumed was not counted as alive until its first heartbeat, up to 5 s later.
- If the backend had been down for more than a minute, the watchdog could end the session as `worker_lost` in that gap.

It did not happen in test 5, because the backend was down for less than a minute. The resume now counts as a heartbeat (`backend/app/hub.py`). The 33 backend tests pass after the change.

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

## Choices I made (open to change)

| Choice | Why |
|---|---|
| A camera's file path, if it is not absolute, is looked up in the worker's `VIDEO_DIR` | The same camera works on the laptop (`samples\`) and on Colab (a Drive folder) |
| Model size `auto` means `m` on an NVIDIA GPU, else `s` | `m` fits easily in the time on a T4 (41.8 ms a frame); on the laptop even `s` gives only 8.4 frames a second |
| The models are loaded once when the worker starts, not at each Start | Start and switch don't wait for model loading |
| The worker keeps the session ID in its `hello` until `video_ended` or `error` has been saved | After a reconnect, the backend can still close the session properly |
| Starting while a session runs stops the old one first, inside the worker too | Never two pipelines at once |
| The Colab notebook reads `WORKER_TOKEN` from Colab Secrets | It never appears in the notebook, its output or the command line |
| The notebook can keep the model files in Drive (`MyDrive/tracker-weights`) | The next run skips the export, which takes a few minutes. They are public models, not personal data |

## Tests

11 new tests in `worker/tests/test_service.py`:
- **Segments (5):**
  - state changes become segments;
  - an unidentified track gets no away time until it is identified;
  - late identification moves all of the track's time;
  - a returning person's away ends where the new track began;
  - a switch time can never go before the open segment's start.
- **Buffer (2):** messages are kept until acked and re-sent in order; each kept message gets a `msg_id`.
- **Gallery (1):** fingerprints survive the trip to the backend and back. People with no fingerprints are skipped.
- **Reader (3):**
  - a clip plays at real speed and then ends;
  - with `loop`, the time keeps counting up;
  - a missing file fails at once; relative paths are looked up in `VIDEO_DIR`.

## Known limits and not tested yet

1. **Colab is untested.** The notebook's code was checked for syntax only.
2. **RTSP is untested.** The reader has a live mode for RTSP (newest frame, clock time), but no camera has been tried. That is phase 2.
3. **Free Colab stops notebooks.** It stops after about 90 minutes without anyone touching the page, and after 12 hours at most. The backend then ends the session as `worker_lost` within a minute, keeping the time recorded so far.
4. **Real leave-and-return is still unchecked.** The laptop webcam clip from step 4 (someone really walking out and back in) is still to come.

## Open question: how Colab reaches the backend

Colab runs in Google's cloud, so it can't reach `http://127.0.0.1:8765` on the laptop.
- **A.** Deploy the backend on Render now, bringing part of step 9 forward. You add the environment variables in Render.
- **B.** A free Cloudflare quick tunnel from the laptop gives the local backend a temporary `https://….trycloudflare.com` address. The laptop must stay on while Colab runs. **Recommended for step 6:** nothing to set up in Render yet, and the backend stays where step 7 will use it.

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
