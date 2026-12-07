# Phase 1 Build Plan

**Goal:** the full flow works on office video files, then gets deployed. An admin clicks Start on a camera and sees live boxes and timers. They can switch cameras, and the dashboard shows each person's working, phone, idle and away time.

Design details are in [ARCHITECTURE.md](ARCHITECTURE.md).

**How we work:** each step ends with a short demo and a note of what was tested and what wasn't. You review it, then commit; I don't commit or push. Secrets (the Neon connection string, tokens) go into `.env` files that you fill in yourself. I never need to see them.

## Folder layout

```
Computer vision/
├── docs/        ARCHITECTURE.md, PLAN.md
├── worker/      models, tracker, activity rules, face re-ID, service, config.yaml
├── backend/     FastAPI app, database models, migrations
├── frontend/    Next.js dashboard
├── notebooks/   colab_worker.ipynb
├── scripts/     export_models.py, benchmark.py, run_offline.py
└── samples/     test videos (not committed)
```

## Steps

### Step 0: Setup

- **You:** create a Neon project with `production` and `dev` branches, a Render account and a GitHub repo. (Python 3.13 was already installed.)
- **Me:** the folder layout, Python environments, `.gitignore` and `.env.example` files. I'll also find 3–5 free stock office clips; if the site blocks automated downloads, I'll send you the links instead.
- **Done when:** both Python environments install cleanly and the test clips have been checked.
- **Status: done 2026-12-04.** Clip notes are in `samples/SOURCES.md`. The Neon `dev` branch was added before step 5.

### Step 1: Models and speed test

- Export YOLO11-pose and YOLO11 detect (sizes n, s and m) to ONNX.
- Write our own ONNX runners: resize the frame, run the model, remove duplicate boxes (NMS) and read the body points.
- Measure speed on the laptop CPU and on a Colab T4 GPU.
- **Done when:** boxes and body points look right on a stock clip, and we have a speed table for each model size and device.
- **Status: done 2026-12-04.** Results are in [results/step1-models.md](results/step1-models.md).

### Step 2: Tracker

- Build ByteTrack: Kalman filter, Hungarian matching, the second matching pass, and boxes moved by prediction alone on skipped frames.
- **Done when:** on a stock clip, people keep their IDs through short occlusions, and we've counted how often IDs switch.
- **Status: done 2026-12-04.** Results are in [results/step2-tracking.md](results/step2-tracking.md). No ID swaps seen; two kinds of false person are carried into step 3.

### Step 3: Activity engine (offline)

- Build the features, rules, smoother and timers, all using video time.
- Add two filters found in step 2: drop "people" inside a monitor or laptop screen, and treat low-score tracks that never move as ghosts (e.g. a jacket on a chair).
- Add `run_offline.py`: a video goes in, and an annotated video plus a CSV of segments come out.
- **Done when:** watched side by side with the stock clips, the segments look right.
- **Status: done 2026-12-04.** Results are in [results/step3-activity.md](results/step3-activity.md). The main people on all 4 desk-height clips are right; overhead CCTV is weaker (monitors aren't detected from above). Three fixes were added after watching: desk objects are remembered for 30 s, walking counts as idle, and the ghost check uses the box instead of the body points.

### Step 4: Face re-ID

- Build the head crop, YuNet, SFace, a face quality score, matching against away people, and the "Unidentified" bucket. The gallery is saved to a local file for now.
- **Done when:** in a clip where someone leaves and comes back, they get the same Person N.
- **Status: done on a test clip 2026-12-04; a real clip is still to come.** Results are in [results/step4-faces.md](results/step4-faces.md). In a clip where both people are hidden for 7 s, each gets her old Person N back. A saved gallery recognises them again in a second run. 10 people across 6 clips were never confused. Still to test on the laptop-webcam clip: someone really walking out and back in.

### Step 5: Backend

- Set up the database tables and migrations on the Neon `dev` branch.
- Build the admin login, the worker WebSocket, idempotent segment saving, the dashboard REST API, and the live relay to browsers.
- **Done when:** tests pass, and a fake-worker script can start a session and save segments.
- **Status: done 2026-12-04.** Results are in [results/step5-backend.md](results/step5-backend.md). The tables are on the Neon `dev` branch. 33 tests pass. The fake worker passed on Neon: a 40 s session with a dropped connection and duplicate messages, and every total matched what it sent. Away is capped at 30 min, as decided.

### Step 6: Worker service and Colab

- Wrap steps 1–4 in a service that connects out to the backend. It handles start, stop and switch, heartbeats, buffering and reconnecting.
- Write a Colab notebook that installs and runs the worker, reading videos from Google Drive.
- **Done when:** start and stop through the API work end to end, with the worker on Colab.
- **Status: done 2026-12-05.** Results are in [results/step6-worker.md](results/step6-worker.md).
  - On Colab (T4, `m` models, videos from Drive, reaching the laptop backend through a Cloudflare quick tunnel), Start and Stop through the API worked. Both people were recognised from an earlier session.
  - On the laptop, switch, a missing video, a loop and a backend restart also worked.
  - A reader bug that processed 8.3 frames a second instead of 10 was found and fixed. The fix is not yet run on Colab.

### Step 7: Dashboard

- Build the pages: Login, Live, People, Person detail, Overview, Cameras, and the "Coming soon" pages.
- **Done when,** all on the laptop: clicking Start shows the live preview and timers, switching cameras works, and people and totals appear correctly.
- **Status: done 2026-12-05, checked by an automated browser test; your own click-through is still to come.** Results are in [results/step7-dashboard.md](results/step7-dashboard.md).
  - A Playwright test logged in, added two cameras from the worker's video list, then started, switched and stopped them. It saw the preview and the timers ticking, and checked that People, a person's page and Overview show the same numbers as the API. It passed with no page errors.
  - It found 7 problems, all fixed. The main one was a Next.js bug on Windows that could leave a page blank after clicking a link.

### Step 7b: Live cameras, and which worker ran each session

Added 2026-12-05, before step 8.
- Track a camera plugged into the worker's computer: a webcam, a phone camera app, or OBS Virtual Camera. The worker reports its cameras, and the Cameras page offers them in a menu. A camera that sends no pictures, or the same picture, for 10 s ends the session with an error.
- Each session saves which worker ran it, and the Live page shows it.
- A worker replaced by a newer one stops instead of reconnecting.
- This is for testing. Office cameras still wait for permission.
- **Done when:** a live camera can be added, started, previewed and timed from the dashboard, and the session ends with a clear message when the camera stops.
- **Status: done 2026-12-05, checked by an automated browser test with OBS Virtual Camera; your own try with a real webcam is still to come.** Results are in [results/step7b-live-cameras.md](results/step7b-live-cameras.md).
  - The test added "E2E Live" from the camera menu, and started it. It saw the LIVE preview, a person and a ticking timer. It then closed OBS, and saw the session end with "stopped sending pictures … Ran on laptop".
  - Started live, a second worker made the first one stop, with a message, and the first did not reconnect.
  - It found 3 problems, all fixed. One was a migration that failed on Neon because of a doubled constraint name from step 5.

### Step 7c: Dashboard redesign and Home page

Added 2026-12-05, before step 8.
- **A new look for every page**, behaving as before: a light theme with a navy sidebar and one violet brand colour. The state colours are unchanged.
- **A public Home page** at `/` explains the flow: camera, AI worker, activity rules, backend, dashboard.
- **Overview tiles** with 7-day trend lines.
- **Smaller additions:**
  - placeholder shapes while pages load;
  - short notices for actions and for sessions that end by themselves.
- **Camera names must be unique.**
- **The preview** is sent at 10 frames a second instead of 5.
- **Done when:** you approve the screenshots, and the step 7 and 7b browser tests pass on the new pages.
- **Status: done 2026-12-05, checked by the browser tests; you approved stage 1 (Home, login, sidebar), and the rest is for your review.** Results are in [results/step7c-redesign.md](results/step7c-redesign.md).

### Step 7d: The phone as a camera

Added 2026-12-07; it comes after step 9, because phone browsers allow the camera only on `https://` sites.
- **What it does:** a "Phone camera" is added on the Cameras page like any camera, with the side it starts with (back or front). The device that presses Start sends its camera's pictures through the backend to whichever worker is connected, laptop or Colab. The pictures are up to 10 a second, with the longer side at most 960 px. The phone shows the marked-up live view as usual.
- **Covers Colab too:** any browser becomes a camera, so this replaces the laptop relay program proposed earlier.
- **Also in this step:** preview pictures go only to a Live page that is on screen, to save Render's data.
- **Tested with:** Chromium's fake camera playing a Pexels clip, so no real camera is switched on. You then try it on your phone.
- **Done when:** a session runs from the phone's camera on the Render site with the worker on Colab.
- **Status: built and tested on the laptop 2026-12-07; your phone and Colab are next.** Results are in [results/step7d-phone-camera.md](results/step7d-phone-camera.md).

### Step 8: Test on your office clips

- **You:** gather the clips, and hand-label about 10 minutes of them in a simple CSV (person, state, from, to). I'll give you a template.
- **Me:** tune the thresholds, then measure accuracy per state, the re-ID success rate and speed against your labels.
- **Done when:** a short results report exists, and we've used it to pick the phase 2 model.

### Step 9: Deploy

- Set up the Neon `production` branch, the Render Web Service (backend) and Static Site (frontend), and the environment variables. Point the worker at the deployed URL.
- **Moved before step 8** on 2026-12-07, so the dashboard can be used from a phone. Free plan, no card, and Neon `production` starting empty.
- **Done when:** the step 7 flow works on the Render URLs.
- **Status: the repo side is ready, and the deploy itself is yours.** Steps are in [DEPLOY.md](DEPLOY.md), and the setup is in [`render.yaml`](../render.yaml).
  - **Checked on the laptop:**
    - the setup file passes Render's published schema;
    - `python -m app.serve` builds an empty database (SQLite) through migration 0003, serves, answers `/api/health`, and allows only the dashboard's address;
    - it refuses to start when the database update fails;
    - the frontend lock file has the Linux packages Render's build needs.
  - **Not checked:** anything on Render itself.

## What I need from you

| When | What |
|---|---|
| Step 0 | Neon `dev` branch; Neon, Render and GitHub accounts |
| Step 5 | The Neon `dev` connection string pasted into `backend/.env` |
| Step 6 | A Google account for Colab and a Drive folder for the videos |
| Step 8 | Your office clips and about 10 minutes of hand labels |
| Step 9 | Environment variables added in Render |
