# Office Activity Tracker — Architecture, Tech Stack & Workflow

Phase 1 design, agreed 2026-12-04. Build steps are in [PLAN.md](PLAN.md).

## 1. Overview

The system watches one camera at a time, finds each person, and decides every moment whether they are **working**, **on their phone**, **idle** or **away**. It logs how long each state lasts, and a web dashboard shows each person's active and inactive time.

**Phase 1 scope**

- Input is office video files: free stock clips first, then our own office clips. No live cameras yet.
- The models run on a Google Colab GPU; the laptop CPU is the fallback.
- People are anonymous ("Person 3") but recognised again by face, across days.
- One camera is tracked at a time.

**Not in phase 1:** live cameras, alerts and AI-written summaries (both shown as "Coming soon"), names for people, several cameras at once, the phase 2 model.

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
| Video source | Google Drive (phase 1) | Each video file is one "camera". Later: office cameras over RTSP. |
| Worker | Colab GPU now; Modal or Vast.ai when live; laptop CPU as fallback | Reads the video, runs the models, tracks people, decides activity, recognises faces, sends results. |
| Backend | Render Web Service | Admin login, REST API for the dashboard, WebSocket hub between the worker and browsers. The only part that writes to the database. |
| Database | Neon Postgres | Cameras, sessions, people, face fingerprints, activity segments. `dev` branch for local work, `production` for deployed. Region: AWS US East 2 (Ohio), so Render services go in Ohio too. |
| Frontend | Render Static Site | The dashboard. |

**Key decisions**

- **The worker connects out to the backend.** Colab needs no tunnel or public endpoint, and the same design works later from an office network behind a firewall.
- **Video never leaves the worker.** Only results and a small preview stream cross the internet. That means low lag, low bandwidth, and no recordings stored anywhere.
- **The backend owns the database.** The worker holds only a worker token, never database credentials.
- **The worker host is swappable.** The worker is plain Python plus ONNX model files. Moving from Colab to Modal, Vast.ai or an office PC changes only where it runs.

## 3. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Languages | Python 3.13 locally, 3.12 on Colab (worker, backend), TypeScript (frontend) | One language for all the vision and server code |
| Video input | OpenCV `VideoCapture` | Reads files now and RTSP cameras later with the same code |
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
| Live preview | JPEG frames over WebSocket, about 5 a second, 640 px wide | Simple, and works through Render |
| Hosting | Render (backend + frontend), Neon (database), Colab (worker) | One platform for both apps |
| Tooling | Git, pytest, ruff, npm | Tests and linting |

## 4. Workflow logic: from frame to stored time

The worker runs three threads, so a slow step never makes the lag build up:

| Thread | Does |
|---|---|
| Reader | Reads frames and keeps only the newest one. Video files are read at real speed. |
| Pipeline | Runs steps 1–8 below on the newest frame, about 10 times a second. |
| Sender | Sends results to the backend, and buffers them if the connection drops. |

For each processed frame, the pipeline does this:

1. **Timestamp.** Video files use the video's own time (frame number ÷ fps), so repeated runs give the same numbers. Live cameras use the clock.
2. **Pose model** → a box and 17 body points for each person.
3. **Object model,** every 2nd frame → boxes for phones, laptops, keyboards, mice and monitors. Desk objects barely move, so the last result is reused in between.
4. **Tracker** → each person keeps the same track ID from frame to frame (section 6).
5. **Features per person** → head direction, wrist positions, how much the body points moved in the last few seconds, the nearest work object, and whether a phone is in or near a hand.
6. **Raw label** for this frame, from the rules in section 5.
7. **Smoother** → the person's state changes only after the new label has held for a few seconds.
8. **Identity and time** → the track is linked to a person by face (section 6). When a person's state changes, the old time segment closes and a new one opens, and both go to the backend.

Alongside these steps, the worker sends the live state of everyone in view once a second. It also sends a preview frame with boxes and labels about 5 times a second.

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
| Processing rate | 10 frames a second |
| Object model | every 2nd frame |
| Dwell before a state change | 3 s (phone: 2 s) |
| Reach to a work object | 1.5 body scales from a wrist |
| Walking speed (idle) | 0.25 box heights per second |
| Desk object memory | 30 s |
| Ghost check | median score ≥ 0.5, or moves ≥ 1 box height; else ghost after 8 s |
| Away grace period | 5 s |
| Face collection window | first 10 s of a new track |
| Face match threshold | cosine ≥ 0.363 (OpenCV's suggested value for SFace) |
| Preview stream | 5 frames a second, 640 px wide |

## 6. Tracking and face re-identification

There are two kinds of ID:

- **Track ID** comes from ByteTrack. It is short-lived and lasts while a person stays in view during one session.
- **Person ID** comes from the face gallery. It is long-lived: Person 3 today is Person 3 tomorrow, on any camera.

**The tracker (ByteTrack) does this on every frame:**

1. The Kalman filter predicts where every known track is now.
2. Hungarian matching pairs those predictions with high-confidence boxes, by how much they overlap.
3. Leftover tracks get a second chance against low-confidence boxes, which keeps half-hidden people tracked.
4. Unmatched boxes start new tracks. Unmatched tracks are kept for the grace period before being dropped.
5. On frames where a model is skipped, the Kalman prediction alone moves the boxes.

**The face re-ID flow:**

1. **A new track appears** and its identity is "pending". The worker cuts out the head using the face body points (nose, eyes, ears) and enlarges it if small. YuNet finds and aligns the face, then SFace makes a fingerprint. The worker keeps the best few faces from the first 10 s, scored by size, sharpness and how front-facing they are.
2. **The fingerprint is compared only with people who are away.** At the start of a session, everyone saved counts as away.
    - If the best match is above the threshold and clearly ahead of the second best, it is the same person and their timers continue.
    - If nothing matches, a new "Person N" is created with a face thumbnail.
3. **A short gap,** under the grace period (someone walks behind a pillar), is handled by the tracker. It re-links the same track and no face check is needed.
4. **A long gap** makes that person away.
5. **No usable face before the track ends:** that time goes to an "Unidentified" bucket on the dashboard instead of being lost.
6. **The gallery learns.** Each confident match adds the new fingerprint to that person, keeping up to 10. Over time this handles changes in lighting and angle better.

Face checks run only when a new track appears, so most of the time they cost almost nothing.

## 7. Time accounting and data model

We store **segments** (who, which state, from, to), never one row per frame. A day's totals are the sum of segment durations, cut to that day. All times are stored in UTC.

For video files, a segment's time is the session's start time on the clock plus the video's own time. This works because files are played at real speed.

IDs are UUIDs created by whichever part makes the row, so the worker can create a person without waiting for the backend.

| Table | Main columns |
|---|---|
| `users` | id, email, password_hash, created_at |
| `cameras` | id, name, source_type (`file` / `rtsp`), source_uri, is_active |
| `sessions` | id, camera_id, started_at, ended_at, end_reason (`stopped` / `switched` / `video_ended` / `worker_lost`) |
| `persons` | id, label ("Person 3"), thumbnail (small JPEG), first_seen_at, last_seen_at, current_state |
| `face_embeddings` | id, person_id, vector (128 floats), quality, created_at |
| `activity_segments` | id (set by the worker), person_id (null = unidentified), session_id, camera_id, state, started_at, ended_at |

Writes are **idempotent**: the worker gives each segment its own ID, so a segment re-sent after a reconnect is never counted twice.

## 8. Camera control and worker messages

**One camera at a time.** When an admin clicks Start on camera 2:

1. If camera 1 is running, the backend sends `stop` for it. The worker closes every open segment at that moment, and those people become `not_monitored`.
2. The backend creates a new session for camera 2 and sends `start` with the video source, the settings and the face gallery.
3. The worker opens the source and replies `started`, and the dashboard shows the live view.

**Messages on the worker WebSocket**

| Direction | Message | Contents |
|---|---|---|
| worker → backend | `hello` | worker id, version, device (GPU or CPU) |
| worker → backend | `heartbeat` | every 5 s: fps, queue size |
| worker → backend | `started` / `video_ended` / `error` | session id, details |
| worker → backend | `person_created` | person id, thumbnail, fingerprints |
| worker → backend | `segment_opened` / `segment_closed` | segment id, person id, state, times |
| worker → backend | `live_state` | once a second: people in view, their state, time in that state |
| worker → backend | preview frame | JPEG bytes, about 5 a second |
| backend → worker | `start` / `stop` | session id, camera source, settings, gallery |
| backend → worker | `ack` | ids of the segments saved |

**When things drop**

- **The worker loses its connection** (a Colab hiccup, or the backend asleep on Render's free plan). It keeps working and buffers results, retrying with growing waits. Once reconnected it sends everything, and acks prevent duplicates.
- **No heartbeat for 60 s.** The backend ends the session as `worker_lost` and closes open segments at the last heartbeat. If the worker later comes back to an ended session, it stops and waits for a new `start`.
- **A video file ends.** The session ends as `video_ended`. For demos, a `loop` setting can replay the file.
- **The dashboard is closed.** Tracking carries on; the dashboard only starts, stops and watches.

## 9. Dashboard screens

| Screen | Shows |
|---|---|
| Login | Admin email and password |
| Live | The camera list, each with a Start/Stop toggle (one active at a time); the live preview with boxes and labels; a side panel of people in view with their state and timer |
| People | A card per person: face thumbnail, label, current state, today's working / phone / idle / away time, active % |
| Person detail | The day as coloured timeline bars per state; daily totals for the last 7 or 30 days |
| Overview | Today's totals for everyone, active vs inactive, people ranked by active % |
| Cameras | Add or edit a camera: its name and video source |
| Alerts | "Coming soon" |
| AI summaries | "Coming soon" |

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
| Face fingerprints are biometric data | Legal exposure | Consent before live cameras; no video stored; small thumbnails only |

**The phase 2 model** is chosen from phase 1's measured results. The leading candidate combines two things:

- one custom YOLO11-pose model that also detects phones, laptops and keyboards, fine-tuned on our office footage;
- a vision-language model that checks unclear cases every few seconds.

**Decided (2026-12-04)**

1. Reading or writing on paper at the desk counts as **working** (head down, hands on desk, no phone).
2. Desk zones that an admin draws for each camera come **after phase 1**. They make "at a workspace" reliable when desk objects are hidden.
