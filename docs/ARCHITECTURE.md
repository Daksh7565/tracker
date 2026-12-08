# Office Activity Tracker — Architecture, Tech Stack & Workflow

Phase 1 design, agreed 2026-12-04. Build steps are in [PLAN.md](PLAN.md).

## 1. Overview

The system watches one camera at a time, finds each person, and decides every moment whether they are **working**, **on their phone**, **idle** or **away**. It logs how long each state lasts, and a web dashboard shows each person's active and inactive time.

**Phase 1 scope**

- Input is office video files: free stock clips first, then our own office clips.
- For testing, a camera plugged into the worker's computer can also be tracked (added at step 7b): a webcam, a phone camera app, or OBS Virtual Camera. Office cameras wait until people have agreed.
- The models run on a Google Colab GPU; the laptop CPU is the fallback.
- People are anonymous ("Person 3") but recognised again by face, across days.
- One camera is tracked at a time.

**Not in phase 1:** live office cameras, alerts and AI-written summaries (both shown as "Coming soon"), names for people, several cameras at once, the phase 2 model.

## 2. Architecture

```
┌─────────────────────────────────────────────┐
│ VIDEO SOURCE                                │
│ Phase 1: office video files (Google Drive)  │
│ Later:   office cameras over RTSP           │
└──────────────────────┬──────────────────────┘
                       │  frames are read here, never uploaded
                       ▼
┌─────────────────────────────────────────────┐
│ WORKER   Python · Colab GPU now             │
│          Modal / Vast.ai when live          │
│                                             │
│ YOLO11-pose + YOLO11 detect                 │
│   → ByteTrack (Kalman + Hungarian)          │
│   → activity rules → smoother               │
│   → face re-ID (YuNet + SFace)              │
│   → time segments                           │
└──────────────────────┬──────────────────────┘
                       │  WebSocket opened BY the worker (no tunnel)
                       │    backend → worker:  start, stop, ack
                       │    worker → backend:  segments, live state,
                       │                       preview frames
                       ▼
┌─────────────────────────────────────────────┐      ┌───────────────────┐
│ BACKEND  FastAPI · Render Web Service       │ SQL  │ NEON POSTGRES     │
│ admin login · REST API · WebSocket hub      ├─────►│ cameras, sessions │
│ the only writer to the database             │      │ persons, faces,   │
└──────────────────────┬──────────────────────┘      │ segments          │
                       │  HTTPS + WebSocket          └───────────────────┘
                       ▼
┌─────────────────────────────────────────────┐
│ FRONTEND Next.js · Render Static Site       │
│ live view · people · timelines · cameras    │
└─────────────────────────────────────────────┘
```

| Part | Runs on | Job |
|---|---|---|
| Video source | Google Drive (phase 1) | Each video file is one "camera". For testing, also a camera on the worker's computer (step 7b). Later: office cameras over RTSP. |
| Worker | Colab GPU now; Modal or Vast.ai when live; laptop CPU as fallback | Reads the video, runs the models, tracks people, decides activity, recognises faces, sends results. |
| Backend | Render Web Service | Admin login, REST API for the dashboard, WebSocket hub between the worker and browsers. The only part that writes to the database. |
| Database | Neon Postgres | Cameras, sessions, people, face fingerprints, activity segments. `dev` branch for local work, `production` for deployed. Region: AWS US East 2 (Ohio), so Render services go in Ohio too. |
| Frontend | Render Static Site | The dashboard. |

**Key decisions**

- **The worker connects out to the backend.** Colab needs no tunnel or public endpoint, and the same design works later from an office network behind a firewall.
- **Video never leaves the worker,** except for a phone camera (step 7d). Only results and a small preview stream cross the internet. That means low lag, low bandwidth, and no recordings stored anywhere. A phone camera's pictures do travel, from the phone through the backend to the worker. They are held only until the worker takes them, and never stored.
- **The backend owns the database.** The worker holds only a worker token, never database credentials.
- **The worker host is swappable.** The worker is plain Python plus ONNX model files. Moving from Colab to Modal, Vast.ai or an office PC changes only where it runs.

## 3. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Languages | Python 3.13 locally, 3.12 on Colab (worker, backend), TypeScript (frontend) | One language for all the vision and server code |
| Video input | OpenCV `VideoCapture`, plus `cv2-enumerate-cameras` to list cameras by name | Reads files, cameras on the worker's computer (DirectShow on Windows), and RTSP cameras later with the same code |
| People + body points | YOLO11-pose (Ultralytics), exported to ONNX | 17 body points per person in one pass |
| Objects | YOLO11 detect (COCO classes), exported to ONNX | Phone, laptop, keyboard, mouse, monitor |
| Model runtime | ONNX Runtime with CUDA on NVIDIA GPUs; OpenVINO on the laptop's Intel GPU; ONNX Runtime as the CPU fallback | Same model files everywhere; Ultralytics is used only to export. Order measured in [step 1](results/step1-models.md) |
| Model size | `m` on an NVIDIA GPU, `s` on the laptop's Intel GPU; never `n`, which misses phones | One setting in the config file |
| Tracker | ByteTrack, our own code: Kalman filter + Hungarian matching (SciPy) | Stable IDs through short occlusions; we control skipped frames and the re-ID hooks |
| Face finding + alignment | YuNet (OpenCV Zoo) | Small, fast, free licence |
| Face fingerprint | SFace (OpenCV Zoo): 128 numbers per face, compared by cosine similarity | Small, fast, free licence |
| Backend | FastAPI, Uvicorn, SQLAlchemy 2, Alembic, psycopg 3, Pydantic | WebSockets and REST in one Python app |
| Auth | One admin account, hashed password, JWT bearer token; a separate token for the worker | Enough for an internal tool |
| Database | Neon Postgres | Survives restarts, free tier, branches for dev and main |
| Frontend | Next.js (static export), Tailwind CSS, Recharts | Static files host free on Render |
| Live preview | JPEG frames over WebSocket, about 10 a second, 640 px wide | Simple, and works through Render |
| Hosting | Render (backend + frontend), Neon (database), Colab (worker) | One platform for both apps |
| Tooling | Git, pytest, ruff, npm | Tests and linting |

## 4. Workflow logic: from frame to stored time

The worker runs three threads, so a slow step never makes the lag build up:

| Thread | Does |
|---|---|
| Reader | Reads frames and keeps only the newest one. Video files are read at real speed. |
| Pipeline | Runs steps 1–8 below on the newest frame, about 10 times a second. |
| Sender | Sends results to the backend, and buffers them if the connection drops. |

In the code (`worker/service/`) these are `source.py`, `runner.py` and `client.py`. The buffer is `outbox.py`, and `mapper.py` applies the step 4 rules live, turning track changes and face decisions into segment messages. A camera's file path, if it is not absolute, is looked up in the worker's `VIDEO_DIR`. So the same camera plays from `samples\` on the laptop and from a Drive folder on Colab. With `loop`, the video time keeps counting up across replays.

For each processed frame, the pipeline does this:

1. **Timestamp.** Video files use the video's own time (frame number ÷ fps), so repeated runs give the same numbers. Live cameras use the clock.
2. **Pose model** → a box and 17 body points for each person.
3. **Object model,** every 2nd frame → boxes for phones, laptops, keyboards, mice and monitors. Desk objects barely move, so the last result is reused in between.
4. **Tracker** → each person keeps the same track ID from frame to frame (section 6).
5. **Features per person** → head direction, wrist positions, how much the body points moved in the last few seconds, the nearest work object, and whether a phone is in or near a hand.
6. **Raw label** for this frame, from the rules in section 5.
7. **Smoother** → the person's state changes only after the new label has held for a few seconds.
8. **Identity and time** → the track is linked to a person by face (section 6). When a person's state changes, the old time segment closes and a new one opens, and both go to the backend.

Alongside these steps, the worker sends the live state of everyone in view once a second. It also sends a preview frame with boxes and labels about 10 times a second.

## 5. Activity states and rules

| State | Meaning | Counts as |
|---|---|---|
| `working` | At a workspace and engaged with it, sitting or standing | Active |
| `phone` | Holding or looking at a phone | Inactive |
| `idle` | In view, not working and not on the phone | Inactive |
| `away` | Left the camera view | Inactive (stored separately from idle) |
| `not_monitored` | Camera off, video ended or worker disconnected | Neither; not stored as a segment |

**Rules, first version.** They are checked in this order, and the first match wins:

1. **Phone:** a phone box touches or sits near a wrist, or sits near the face. This counts whether the person is walking or not.
2. **Idle, if walking:** a box moving faster than a quarter of its own height per second. Walking past a desk is not working at it.
3. **Working:** the hands (or elbows) are within reach of a laptop, keyboard, mouse or monitor, and the face is not clearly turned away from it. Standing still at the desk counts. Writing on paper counts when it is done at a desk with a work object, because the COCO model rarely detects desks or paper.
4. **Idle:** anything else while in view, such as leaning back, turning away from the desk, or standing away from any workspace.

Distances are measured in body scales (about one shoulder width), so the same values work near and far from the camera. The object model often misses desk objects (the person hides them, blur, odd angles), so each laptop, keyboard, mouse or monitor is remembered for 30 s after it was last seen. Phones are never remembered.

**False people are filtered before any time is counted** (found in step 2):

- **People on screens:** a person box lying at least 80% inside a monitor or laptop box is dropped.
- **Ghosts:** each new track is "pending" until it shows a confident score (median ≥ 0.5 over 4 s) or moves at least one box height from where it started. Still undecided after 8 s, it becomes a ghost, for example a jacket on a chair. Its time is held back, not counted, and is released if it later proves to be a person.

**Away** comes from the tracker, not the rules. When a person is unseen for longer than the grace period, they become away from the moment they were last seen.

**Smoothing.** Each frame's raw label goes into a rolling window of a few seconds. The state switches only when a new label has won that window for the minimum time (the "dwell"). One bad frame cannot flip a state. The switch is dated back to where the new label's run began, so the smoothing delay does not move time from one state to another.

**Starting values.** All of these live in one config file and are tuned on test clips in step 8 of the plan.

| Setting | Start value |
|---|---|
| Processing rate | up to 30 frames a second (raised from 10 on 2026-12-05; the laptop manages about 10; Colab's T4 not yet measured at this setting) |
| Object model | every 2nd frame |
| Dwell before a state change | 3 s (phone: 2 s) |
| Reach to a work object | 1.5 body scales from a wrist |
| Walking speed (idle) | 0.25 box heights per second |
| Desk object memory | 30 s |
| Ghost check | median score ≥ 0.5, or moves ≥ 1 box height; else ghost after 8 s |
| Away grace period | 5 s |
| Face collection window | first 10 s of a new track, a check every 0.3 s; then once a second until a face is found |
| Face quality | at least 0.10 (detection score × size × sharpness × front-facing) and 24 px wide |
| Face match | cosine ≥ 0.363 (OpenCV's suggested value for SFace), 0.05 ahead of the runner-up; needs 3 faces, or the end of the window |
| Preview stream | 10 frames a second (5 until 2026-12-05), 640 px wide |
| Away cap ("left for the day") | away counts for at most 30 min per absence |
| Worker lost | no heartbeat for 60 s |

## 6. Tracking and face re-identification

There are two kinds of ID:

- **Track ID** comes from ByteTrack. It is short-lived and lasts while a person stays in view during one session.
- **Person ID** comes from the face gallery. It is long-lived: Person 3 today is Person 3 tomorrow, on any camera.

**The tracker (ByteTrack) does this on every frame:**

1. Two boxes on one person (for example the whole body and the upper body) are reduced to one: boxes whose body points coincide are the same person. Added 2026-12-08 ([docs/results/task3-double-boxes.md](results/task3-double-boxes.md)).
2. The Kalman filter predicts where every known track is now.
3. Hungarian matching pairs those predictions with high-confidence boxes, by how much they overlap.
4. Leftover tracks get a second chance against low-confidence boxes, which keeps half-hidden people tracked.
5. A leftover box whose body points sit where a track's were, lost under a second ago, takes that track back. This catches one person's box switching between whole and upper body. Added 2026-12-08.
6. Unmatched boxes start new tracks. Unmatched tracks are kept for the grace period before being dropped.
7. On frames where a model is skipped, the Kalman prediction alone moves the boxes.

**The face re-ID flow:**

1. **A new track appears** and its identity is "pending". The worker cuts out the head using the face body points (nose, eyes, ears) and enlarges it if small. YuNet finds and aligns the face, then SFace makes a fingerprint. The worker keeps the best few faces from the first 10 s, scored by size, sharpness and how front-facing they are.
2. **The fingerprint is compared only with people who are away.** At the start of a session, everyone saved counts as away.
    - If the best match is above the threshold and clearly ahead of the second best, it is the same person and their timers continue.
    - If nothing matches, a new "Person N" is created with a face thumbnail.
3. **A short gap,** under the grace period (someone walks behind a pillar), is handled by the tracker. It re-links the same track and no face check is needed.
4. **A long gap** makes that person away.
5. **No usable face before the track ends:** that time goes to an "Unidentified" bucket on the dashboard instead of being lost. Unidentified tracks get no "away" time, because nobody knows who left.
    - After the 10 s window the worker keeps looking once a second, so someone who arrived with their back to the camera is identified when they turn round, and all of their track's time goes to them.
    - Only tracks that passed the ghost check (section 5) can create a person.
6. **The gallery learns.** Each confident match adds the new fingerprint to that person, keeping up to 10. Over time this handles changes in lighting and angle better.

Face checks run only when a new track appears, so most of the time they cost almost nothing.

## 7. Time accounting and data model

We store **segments** (who, which state, from, to), never one row per frame. All times are stored in UTC.

**How time is counted** (in `backend/app/reports.py`):

- A day's totals are the segment time inside that day, in the viewer's timezone. The dashboard sends its browser's timezone, so "today" is the office's day.
- A segment that is still open counts up to now.
- **Away counts for at most 30 minutes per absence** (decided 2026-12-04). After that the person has "left for the day" and shows as `left`, so a visitor's or passer-by's away time stops growing. The stored segment keeps its real length; the cap applies only when time is added up.
- Active % = working ÷ (working + phone + idle + away).

For video files, a segment's time is the session's start time on the clock plus the video's own time. This works because files are played at real speed.

IDs are UUIDs created by whichever part makes the row, so the worker can create a person without waiting for the backend.

| Table | Main columns |
|---|---|
| `users` | id, email, password_hash, created_at |
| `cameras` | id, name (unique among the cameras in the list, case ignored; a removed camera's name can be used again), source_type (`file` / `device` / `browser` / `rtsp`), source_uri, is_active (false = removed from the list). For `device`, source_uri is the camera's name on the worker's computer, e.g. `OBS Virtual Camera`. For `browser` (a phone camera), it is the side it starts with, `back` or `front` |
| `sessions` | id, camera_id, status (`starting` / `running` / `ended`), started_at, ended_at, end_reason (`stopped` / `switched` / `video_ended` / `worker_lost` / `error`), last_heartbeat_at, error, worker_id and worker_device (which worker ran it, e.g. `laptop`, `ov-gpu, yolo11s`) |
| `persons` | id, label ("Person 3"), thumbnail (small JPEG), first_seen_at, last_seen_at |
| `face_embeddings` | id, person_id, vector (128 float32), quality, created_at |
| `activity_segments` | id (set by the worker), person_id (null = unidentified), session_id, camera_id, state, started_at, ended_at (null = still open) |

A person's current state is not stored. It is worked out from their open segment in the running session, so it can never go stale.

Writes are **idempotent**: the worker gives each segment its own ID, so a segment re-sent after a reconnect is never counted twice. When a track is identified late, the worker re-sends its segments with the person filled in, and that time moves from Unidentified to the person.

## 8. Camera control and worker messages

**One camera at a time.** When an admin clicks Start on camera 2:

1. If camera 1 is running, the backend sends `stop` for it. The worker closes every open segment at that moment, and those people become `not_monitored`.
2. The backend creates a new session for camera 2 and sends `start` with the video source, the settings and the face gallery.
3. The worker opens the source and replies `started`, and the dashboard shows the live view.

**Messages on the worker WebSocket** (`/ws/worker`, with `Authorization: Bearer <WORKER_TOKEN>`). The exact fields are in `backend/app/schemas.py`.

| Direction | Message | Contents |
|---|---|---|
| worker → backend | `hello` | Must be the first message. Worker id, version, device (GPU or CPU), the session it is still running after a reconnect (if any), the video files in its `VIDEO_DIR`, the names of the cameras on its computer, and its `features` (`browser`: it can take phone cameras; the backend won't start a phone camera on a worker without it) |
| worker → backend | `videos` / `devices` | The video file list or the camera list again, whenever it changes (checked every 30 s). The backend passes both to browsers in `status`, for the Cameras page's menus. It also keeps the latest non-empty camera list in memory after its worker disconnects, and sends it as `last_devices` while no worker is connected. A worker with no camera (Colab) doesn't replace it; a backend restart forgets it |
| worker → backend | `heartbeat` | every 5 s: session id, fps, queue size |
| worker → backend | `started` / `video_ended` / `error` | session id; `started` gives the worker's clock at video time 0 |
| worker → backend | `person_created` / `person_updated` | person id, label, thumbnail, all of their current fingerprints (base64 of 128 float32) |
| worker → backend | `segment_opened` / `segment_closed` | segment id, session id, person id (null = unidentified), state, times |
| worker → backend | `live_state` | once a second: people in view, their state, time in that state. Passed to browsers as sent |
| worker → backend | preview frame | a binary message of JPEG bytes, about 10 a second; its longer side is at most 640 px |
| worker → backend | `next_frame` | a phone camera's session is ready for its next picture. Sent as the worker takes a picture, so the next one travels while this one is processed, and again after 1 s with none (a request lost in a reconnect) |
| backend → worker | phone camera picture | a binary message: the session's 16-byte UUID, then the JPEG. One per `next_frame`, the newest the phone sent, so the worker is never sent more than it uses |
| backend → worker | `start` / `stop` | session id, camera source, settings, and the gallery with `next_number` (so labels carry on) |
| backend → worker | `ack` / `nack` | Every person and segment message carries a `msg_id`. `ack` lists the ones saved; the worker deletes them from its buffer. `nack` means it can never be saved (drop it), or with `retry: true` that the database was unavailable (send it again later) |

Person and segment messages are saved by **one saver queue** in the backend: in arrival order, in batches, with one database transaction per batch. Live state and preview frames skip the queue, so a slow database never holds up the live view. Measured with the backend on the laptop, 227 ms from Neon per round trip: saves took seconds, but live messages still reached a browser in 2 ms.

**Browsers** connect to `/ws/live` and send `{"type": "auth", "token": <login token>}` first. They then get `status` messages (worker connected, current session) and the worker's `live_state`. Preview frames come only after `{"type": "frames", "on": true}`: the dashboard sends it while its Live page is on screen, and `on: false` when it leaves or the tab is hidden, because every frame sent counts against Render's 5 GB a month. A slow browser only misses preview frames, never status.

**A phone camera** (step 7d): the dashboard that presses Start asks for its device's camera, starts the session, then connects to `/ws/camera` with `{"type": "auth", "token": ..., "camera_id": ...}`. After `{"type": "ready"}` it sends JPEG pictures as binary messages. It sends up to 10 a second, the longer side at most 960 px, quality 0.7, and takes a new one only once the last has left, so a slow upload lowers the rate instead of adding lag. The backend keeps only the newest and passes it on when the worker asks. A second device connecting for the same camera takes over (the first is closed with code 4000). When the session ends, the link is closed with 4001 and the dashboard lets go of the camera. With no picture for 10 s (the page closed, the phone locked), the worker ends the session with an error.

**When things drop**

- **The worker loses its connection** (a Colab hiccup, or the backend asleep on Render's free plan). It keeps working and buffers results, retrying after 1, 2, 4 … up to 30 s. Once reconnected it sends everything, and acks prevent duplicates. Live state and preview frames made while offline are dropped. The buffer holds 100,000 messages; past that the oldest are dropped and logged. Reconnecting to the running session counts as a heartbeat.
- **No heartbeat for 60 s.** The backend ends the session as `worker_lost` and closes open segments at the last heartbeat. If the worker later comes back to an ended session, it stops and waits for a new `start`. Anything it still sends for that session is kept only up to the session's end.
- **The worker restarts** (says `hello` with no session while the backend thinks one is running). The session ends as `worker_lost`; the admin clicks Start again.
- **A second worker connects.** The newest connection wins. The older one is closed with code 4000 ("replaced by worker <id>") and stops rather than reconnecting, so two workers never take turns knocking each other off.
- **A video file ends.** The session ends as `video_ended`. For demos, a `loop` setting can replay the file.
- **A live camera stops** (unplugged, taken by another app, or OBS closed). If no picture comes, the worker tries to reopen the camera for 10 s. If the same picture repeats for 10 s, which is what OBS Virtual Camera sends once OBS closes, it gives up without reopening. Either way the session ends as `error` with "camera '<name>' stopped sending pictures".
- **The dashboard is closed.** Tracking carries on; the dashboard only starts, stops and watches.

## 9. Dashboard screens

| Screen | Shows |
|---|---|
| Home (`/`, no login) | What the tracker does, for someone new: a drawn picture of the Live page (made-up figures), the five steps from camera to dashboard (animated, or step through them), the four states and the active % formula, and what is and isn't kept. A "Log in" button, or "Open dashboard" when already logged in |
| Login | Admin email and password |
| Live | The camera list, each with a Start/Stop toggle (one active at a time); the live preview with boxes and labels, under a bar with the camera's name, a LIVE tag for a live camera, the timer and the fps; while this device is a phone camera, a strip saying so, with a button for its other camera; a side panel of people in view with their state and timer; after a run, how it ended and which worker ran it |
| People | A card per person: face thumbnail, label, current state, the day's working / phone / idle / away time, active % |
| Person detail | The day as coloured timeline bars per state; daily totals for the last 7 or 30 days |
| Overview | The day's totals for everyone as five tiles (active %, then each state), each with its last-7-days trend line; the active % tile also shows the change against the earlier days' average. Below, people ranked by active % |
| Cameras | Add or edit a camera: its name and source. A video file or a live camera on the worker's computer is picked from the lists the worker reports, or typed; a phone camera needs only the side it starts with (back or front); an RTSP address is typed. A new live camera takes the camera's own name until one is typed. With no worker connected, the camera menu offers the cameras the last worker reported, and says which worker and when. Names must be unique (any case) |
| Alerts | "Coming soon" |
| AI summaries | "Coming soon" |

**How it is built** (`frontend/`, decided at step 7):

- **A static site.** `npm run build` writes plain files to `frontend/out/`, with no server of its own. The backend address is baked in at build time from `NEXT_PUBLIC_API_URL` (default `http://127.0.0.1:8765`). Because the pages are made before any person exists, a person's page is `/person/?id=…&date=…`, not `/person/<id>`.
- **Login.** The login token is kept in the browser's local storage for its 12 hours, so it survives new tabs and restarts. Any 401 from the API, or the live link closing with code 4401, logs out.
- **Live data.** One `/ws/live` link per tab gives the status, `live_state`, and preview frames while the Live page is on screen. It reconnects after 1–10 s. The other pages read the API and refresh every 10 s while they show today.
- **Trends.** Overview's trend lines come from `GET /api/overview/daily?days=7` (1 to 90 days): everyone's totals per day, the same shape as a person's daily totals. A day with nothing tracked counts as 0:00 for each state, but has no active % (a gap, not 0 %).
- **Time.** Days, times and "today" are in the browser's timezone, which is sent to the API with each request.
- **Look** (redesigned at step 7c). Light theme only, laptop first:
  - a navy sidebar; one brand colour, violet `#5b45e0`, used for buttons, links, the logo and the active % trend;
  - the Inter font, bundled into the build, so nothing is fetched from Google when the page opens.
- **Phones.** The sidebar becomes a row of links under the top bar. The Cameras list stacks each camera. Overview's ranking table scrolls sideways.
- **Loading and notices.**
  - While a page waits for data it shows grey placeholder shapes, and screen readers hear "Loading…".
  - Short notices (toasts) confirm actions such as starting, stopping, adding or removing a camera.
  - A notice also appears on any page when a session ends by itself: camera error, video ended, or the worker gone.
  - Notices only repeat what a page already shows. For example, the Live page's "Last run" line gives the same error.
- **State colours**, the same in the dashboard and in the worker's preview boxes: working `#00b894`, on phone `#f47230`, idle `#257de0`, away `#c2c2c2`. They were checked with a colour-blindness validator, and the state's name is always written next to the colour. Each chart has a table view with the same numbers. Each trend line lists every day's value for screen readers, and shows it on hover or with the arrow keys.

## 10. Risks, limits and phase 2

| Risk | Effect | Plan |
|---|---|---|
| Cameras looking straight down | Phones hidden by head and hands; rough body points (seen in step 1) | Mount cameras at an angle (front or side, head height to 45° down), at least 1080p |
| Faces too small or turned away | Re-ID fails, so more time is "Unidentified" | Measure on our clips. Phase 2 fallback: re-ID by body and clothing (OSNet) |
| Small or hidden phones | Phone time is missed | Measure. Phase 2: fine-tune on phone-in-hand images |
| Unclear activities (reading paper, thinking, a work call) | Wrong label | Phase 2: a vision-language model checks unclear cases |
| Two people cross paths | Track IDs can swap | Phase 2: a periodic face check on people in view |
| Colab disconnects or gives no GPU | Tracking stops | Laptop CPU fallback; Modal or Vast.ai for live |
| Render's free plan sleeps | Up to about a minute of cold start; the worker reconnects | Paid Starter plan when live |
| Render's free plan sends 5 GB a month | A Live page on screen gets the preview, about 0.75 GB an hour (estimate). A phone camera adds its pictures to the worker, about 1.9 GB an hour (measured on a sample clip at 54 KB each; a real phone's are likely bigger). With no card on file, Render pauses the services for the rest of the month when it runs out | Previews go only to a Live page that is on screen (done in step 7d); a card, or a paid plan, when live |
| Face fingerprints are biometric data | Legal exposure | Consent before live cameras; no video stored; small thumbnails only |

**The phase 2 model** is chosen from phase 1's measured results. The leading candidate combines two things:

- one custom YOLO11-pose model that also detects phones, laptops and keyboards, fine-tuned on our office footage;
- a vision-language model that checks unclear cases every few seconds.

**Decided (2026-12-04)**

1. Reading or writing on paper at the desk counts as **working** (head down, hands on desk, no phone).
2. Desk zones that an admin draws for each camera come **after phase 1**. They make "at a workspace" reliable when desk objects are hidden.
3. **Away is capped at 30 minutes** per absence ("left for the day"), so visitors and passers-by don't pile up away time (section 7).
4. **Until the backend is deployed (step 9), Colab reaches it on the laptop through a free Cloudflare quick tunnel** (decided 2026-12-05). The worker still connects out; the tunnel only gives the laptop's backend a temporary public `https://` address. The laptop must stay on, and the address changes each time the tunnel restarts.
5. **Deploy before step 8, on Render's free plan, with no card** (decided 2026-12-07). The Neon `production` branch is used, starting empty. Render's free plan has no pre-deploy step and no shell, so:
   - the backend updates the database each time it starts (`python -m app.serve`);
   - the admin login is created from the laptop.

   Setup: [`render.yaml`](../render.yaml) and [DEPLOY.md](DEPLOY.md).
6. **The phone as a camera** (decided 2026-12-07, step 7d, after the deploy). The dashboard in a phone's browser sends its camera's pictures, the longer side at most 960 px, through the backend to whichever worker is connected, laptop or Colab. Phone browsers allow the camera only on `https://` sites, which the deploy provides. A phone camera is a camera on the Cameras page like any other ("2A"); the device that presses Start sends the pictures.
