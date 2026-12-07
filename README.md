# Office Activity Tracker

Watches an office camera, works out whether each person is working, on their phone, idle or away, and logs how long. A web dashboard shows each person's active and inactive time. Phase 1 runs on office video files.

- **New here? Start with [docs/SETUP.md](docs/SETUP.md)**: step-by-step setup for developers
- [Architecture, tech stack and workflow](docs/ARCHITECTURE.md)
- [Phase 1 build plan](docs/PLAN.md)
- [Open tasks](Open.md)

## Layout

| Folder | Holds |
|---|---|
| `docs/` | Design and plan |
| `worker/` | Vision pipeline: models, tracker, activity rules, face re-ID, service |
| `backend/` | FastAPI app, database models, migrations |
| `frontend/` | Next.js dashboard (plan step 7) |
| `notebooks/` | Colab notebooks: GPU speed test (plan step 1), the worker on a GPU (plan step 6) |
| `scripts/` | Model export, speed test, offline runs, command-line control |
| `samples/` | Test videos (not committed; see `samples/SOURCES.md`) |

## Setup (Windows, PowerShell, from this folder)

The full walk-through, with settings, models, sample videos and troubleshooting, is in [docs/SETUP.md](docs/SETUP.md). The short version:

Needs Python 3.13 (Colab runs 3.12; the code stays compatible with both) and Node.js.

```powershell
py -3.13 -m venv worker\.venv
worker\.venv\Scripts\python -m pip install -r worker\requirements.txt -r scripts\requirements-export.txt
worker\.venv\Scripts\python -m pip install -e worker

py -3.13 -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
```

Then copy `worker\.env.example` to `worker\.env` and `backend\.env.example` to `backend\.env`, and fill them in.

## Models (plan step 1)

```powershell
worker\.venv\Scripts\python scripts\export_models.py      # YOLO11 n/s/m -> worker\weights\*.onnx
worker\.venv\Scripts\python scripts\check_models.py --size m --backend ov-cpu   # our pipeline vs Ultralytics
worker\.venv\Scripts\python scripts\benchmark.py --label laptop                 # speed table -> outputs\
worker\.venv\Scripts\python -m pytest worker\tests
```

GPU numbers: open `notebooks/colab_benchmark.ipynb` in Colab and run all.

## Tracking (plan step 2)

```powershell
worker\.venv\Scripts\python scripts\run_tracking.py            # annotated videos + summary -> outputs\track\
```

## Activity on video files (plan step 3)

```powershell
worker\.venv\Scripts\python scripts\run_offline.py             # default clips -> outputs\activity\
worker\.venv\Scripts\python scripts\run_offline.py --clips "sample video\my-clip.mp4"
```

Per clip you get an annotated video (box colour = state), a timeline image, a CSV of time segments, a CSV of per-frame features for tuning, and the time per state per person in `summary.md`. Thresholds live under `activity:` and `filters:` in `worker\config.yaml`.

## Face re-ID (plan step 4)

```powershell
worker\.venv\Scripts\python scripts\download_face_models.py      # YuNet + SFace -> worker\weights\
worker\.venv\Scripts\python scripts\run_offline.py --gallery outputs\gallery   # remember people between runs
worker\.venv\Scripts\python scripts\make_leave_return_clip.py samples\pexels-8449543-hd_1920_1080_25fps.mp4 --hide 6 13 --region 0 0 1 1 --out outputs\test-clips\8449543-all-leave.mp4
```

`run_offline.py` now uses faces by default (`--no-faces` to skip) and reports time per person. Without `--gallery` each clip starts with nobody known. Face galleries are biometric data: keep them under `outputs\`, which is never committed.

## Backend (plan step 5)

`backend\.env` needs `DATABASE_URL` (Neon `dev`), `JWT_SECRET` and `WORKER_TOKEN`; see `backend\.env.example`. Run these from the `backend` folder:

```powershell
cd backend
.venv\Scripts\python -m alembic upgrade head                        # create or update the tables
.venv\Scripts\python -m app.cli create-admin --email you@example.com  # asks for a password (12+ characters)
.venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8765 --reload
.venv\Scripts\python -m pytest                                      # on a throwaway SQLite file
```

The API docs are at http://127.0.0.1:8765/docs while it runs. Port 8765 is used because 8000 and 8001 are taken on this laptop.

To test without any video, run a fake worker from the repo folder with the backend running. It asks for the admin email and password, plays a 40 s session, and checks the stored totals:

```powershell
backend\.venv\Scripts\python scripts\fake_worker.py
cd backend; .venv\Scripts\python -m app.cli purge-camera --name "Fake camera (test)"   # remove its test data
```

## Worker service (plan step 6)

`worker\.env` needs `BACKEND_URL` and `WORKER_TOKEN` (the same value as in `backend\.env`); see `worker\.env.example`. With the backend running, start the worker from the repo folder. It connects to the backend and waits for a camera to start:

```powershell
cd worker; .venv\Scripts\python -m service                # Ctrl+C to stop
```

While a camera runs, the worker logs a stats line every 30 s:
- pictures a second;
- the milliseconds per picture of each step: body model, object model, faces, tracking, preview, and waiting for the next picture;
- for a phone camera, how many pictures arrived and how long each took after the worker asked.

The Colab notebook explains how to read it.

Control it from the dashboard (below), or from the command line with `scripts\control.py`. It asks for the admin email and password once and keeps the login for 12 hours in `outputs\`. A camera's video path is looked up in the worker's `VIDEO_DIR` (default `samples\`) unless it is absolute.

```powershell
backend\.venv\Scripts\python scripts\control.py add "Desk A" pexels-8449543-hd_1920_1080_25fps.mp4
backend\.venv\Scripts\python scripts\control.py start "Desk A" --loop   # --loop replays the video
backend\.venv\Scripts\python scripts\control.py status
backend\.venv\Scripts\python scripts\control.py people --tz Asia/Kolkata
backend\.venv\Scripts\python scripts\control.py stop
```

Add `--url https://<your backend>` to control a backend that isn't on this laptop.

**On Colab:** open `notebooks/colab_worker.ipynb` in Colab. It clones this repo, so push first.
- **Settings:** add `WORKER_TOKEN` in Colab Secrets (the same value as on Render), and run all. The backend address is set to the Render backend.
- **First cells:** it wakes Render, then measures Colab's round trip to it.
- **Videos:** for video-file cameras, put the videos in a Drive folder. Phone cameras need none.

The notebook explains each step.

With the backend on Render, put its address in `BACKEND_URL`: see [docs/DEPLOY.md](docs/DEPLOY.md). With the backend on the laptop, Colab can't reach `127.0.0.1`. Give the local backend a temporary public address with a free [Cloudflare quick tunnel](https://github.com/cloudflare/cloudflared/releases) (`cloudflared-windows-amd64.exe`), and use the `https://….trycloudflare.com` address it prints. The address changes each time the tunnel restarts.

```powershell
cloudflared-windows-amd64.exe tunnel --url http://127.0.0.1:8765
```

## Dashboard (plan step 7)

With the backend running (and the worker, to start cameras), from the repo folder:

```powershell
cd frontend
npm install        # first time only
npm run dev        # then open http://localhost:3000 and log in with the admin email and password
```

http://localhost:3000 opens the Home page, which explains how the tracker works and needs no login. Its **Log in** button leads to the dashboard. The pages after login are Live, People, Overview and Cameras.

The dashboard talks to `http://127.0.0.1:8765` unless `NEXT_PUBLIC_API_URL` says otherwise. The backend's `FRONTEND_ORIGIN` must include the dashboard's address (`http://localhost:3000` here).

`npm run build` writes the dashboard as a static site to `frontend\out\`, which is what Render serves. The backend address is fixed at build time, so set it first: `$env:NEXT_PUBLIC_API_URL = "https://<your backend>"; npm run build`.

**End-to-end test** (Playwright, a real browser). It needs the backend, a worker and the dashboard already running, and an admin login.
- It starts on the Home page and logs in from there.
- It adds two cameras, "E2E Desk B" and "E2E Desk C", on clips 3253209 and 9883925, and checks that the form refuses a third with the same name as one of them.
- It plays both, and checks each page against the API.
- A second test opens every page at phone width and checks that none is wider than the screen.
- It was run against the static build; `npm run dev` should also work, but that is untested.

```powershell
cd frontend
npx playwright install chromium                       # first time only, about 150 MB
npm run build; ..\backend\.venv\Scripts\python -m http.server 3000 -d out     # leave running; test in a second window
$env:E2E_EMAIL = "you@example.com"; $env:E2E_PASSWORD = Read-Host -MaskInput "Password"
npx playwright test                                   # about 70 s; add $env:E2E_SHOTS = "..\outputs\step7" for screenshots
cd ..\backend; .venv\Scripts\python -m app.cli purge-camera --name "E2E Desk B" --yes; .venv\Scripts\python -m app.cli purge-camera --name "E2E Desk C" --yes
```

The purge removes the test cameras, their time, and anyone seen only on them.

## Live cameras (plan step 7b)

For testing, the worker can track a camera plugged into its own computer: the laptop webcam, a phone camera app such as Iriun, or OBS Virtual Camera. Colab has no camera, so this works only with the worker on the laptop. With the worker on Colab, use a phone camera instead (step 7d, below).

After pulling this step, update once:

```powershell
cd backend; .venv\Scripts\python -m alembic upgrade head; cd ..        # migrations 0002 and 0003 (already done on Neon dev)
worker\.venv\Scripts\python -m pip install -r worker\requirements.txt  # adds cv2-enumerate-cameras, which lists the cameras
```

Then restart the backend and the worker. The worker's log lists the cameras it found:
- **Which worker:** the camera list comes from the worker on the laptop. Colab has no camera, so it lists none.
- **To add one:** on the Cameras page, click Add camera, then choose **Live camera** and pick it from the menu. The Name fills in with the camera's own name; type over it if you like.
- **With the worker stopped:** the menu still offers the cameras the laptop worker last reported, and says when. Start the worker before starting the camera. The backend forgets the list when it restarts, until a worker connects again.
- **For OBS:** set up a scene in OBS, then click **Start Virtual Camera** (bottom right) before starting the camera in the dashboard.

If a camera sends no pictures, or the same picture, for 10 s, the session ends with "camera '…' stopped sending pictures". The Live page says so, and which worker ran it.

**End-to-end test with OBS** (`frontend/e2e/live-camera.spec.ts`).
- **Setup:** OBS plays a clip, and its Virtual Camera is started.
- **What it does:** it adds "E2E Live", starts it, then closes OBS and checks that the session ends with that message.
- **Before a re-run:** start the Virtual Camera again.

```powershell
cd frontend
$env:E2E_DEVICE = "OBS Virtual Camera"; $env:E2E_DEVICE_STOP = "C:\Windows\System32\taskkill.exe /IM obs32.exe /F"   # obs64.exe on 64-bit OBS
npx playwright test live-camera                       # plus E2E_EMAIL and E2E_PASSWORD as above
cd ..\backend; .venv\Scripts\python -m app.cli purge-camera --name "E2E Live" --yes
```

**Camera menu test** (`frontend/e2e/camera-list.spec.ts`). Run it with the backend up and **no worker running**. It starts the laptop worker and stops it again, and saves nothing.

```powershell
cd frontend
$env:E2E_WORKER_CMD = ".venv\Scripts\python.exe -m service --worker-id laptop"; $env:E2E_WORKER_CWD = "..\worker"
npx playwright test camera-list                       # plus E2E_EMAIL and E2E_PASSWORD as above
```

## Phone cameras (plan step 7d)

A phone's own camera can be tracked through the dashboard in its browser, with no app. The phone sends its pictures through the backend to the connected worker, on the laptop or on Colab. Phone browsers allow the camera only on `https://` sites, so on a phone this works on the Render site, not on http://localhost:3000. (A computer's browser allows it on `localhost` too.)

After pulling this step, update once, then restart the backend and the worker:

```powershell
cd backend; .venv\Scripts\python -m alembic upgrade head; cd ..        # migration 0004 (Render runs it by itself)
```

The worker must be this version (0.9.0) or newer. An older one is still accepted, but Start on a phone camera says "The connected worker is too old for browser cameras". On Colab, run the notebook again so it pulls the new code.

- **To add one:** on the Cameras page, click Add camera, choose **Phone camera**, name it, and pick the side it starts with: Back camera or Front camera.
- **To start it:** press Start on the Live page **on the phone**. The phone asks to use its camera, then sends up to 10 pictures a second. The device that presses Start is the camera, so pressing it on the laptop makes the laptop's camera the source.
- **While it runs:** keep that page open with the screen on. Other dashboard pages are fine. **Use front camera** / **Use back camera** switches sides without stopping. With no pictures for 10 s (page closed, phone locked), the session ends with "camera '…' stopped sending pictures (keep its page open, with the screen on)".
- **A second device** that presses Start on the same camera takes over, and the first is told so.
- **Data:** preview pictures now go only to a dashboard showing the Live page on screen. On Render's 5 GB a month, a phone camera uses about 1.9 GB per hour of tracking, plus about 0.5 GB an hour while a Live page shows it. See [docs/DEPLOY.md](docs/DEPLOY.md).

**End-to-end test** (`frontend/e2e/phone-camera.spec.ts`). Chromium's fake camera plays a clip, at phone size, so no real camera is switched on.
- **Setup:** the backend, a worker and the dashboard running, as for the step 7 test. The worker needs no camera.
- **What it does:** it adds "E2E Phone", starts it, checks the preview, the People page (tracking goes on, no preview pictures come), the front camera and Stop. It then starts again and closes the page, and checks that the session ends after 10 s with the message above.

```powershell
worker\.venv\Scripts\python scripts\fake_camera.py      # first time only: writes outputs\phone-camera\fake-camera.mjpeg
cd frontend
$env:E2E_FAKE_CAMERA = (Resolve-Path ..\outputs\phone-camera\fake-camera.mjpeg).Path
npx playwright test phone-camera                      # plus E2E_EMAIL and E2E_PASSWORD as above
cd ..\backend; .venv\Scripts\python -m app.cli purge-camera --name "E2E Phone" --yes
```

## Deploy on Render (plan step 9)

The dashboard and backend run on Render's free plan, on the Neon `production` branch. The models still run on the laptop or on Colab, which connect to Render instead of the laptop backend. [`render.yaml`](render.yaml) describes both services. [docs/DEPLOY.md](docs/DEPLOY.md) has the steps, and the free plan's limits: 5 GB of data a month, and sleep after 15 minutes.

Render starts the backend with `python -m app.serve`, which updates the database and then serves on `$PORT`. Don't run it on the laptop while your own backend is running on the same database: both would pick up the same running session.

Results of each step are in `docs/results/`.
