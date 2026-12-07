# Developer setup

This guide gets the Office Activity Tracker running on your own computer: the backend, the worker (the AI models) and the dashboard. Expect about 30–45 minutes, mostly downloads.

**Tested:** these steps were followed on a fresh clone, on Windows 11 with PowerShell, on 2026-12-07. See [What was checked](#what-was-checked) at the end. macOS and Linux commands are given in [On macOS or Linux](#on-macos-or-linux), but they weren't tested there.

## 1. What you're setting up

```
video file / webcam / phone ──> worker (AI models) ──WebSocket──> backend (FastAPI) <──> database
                                                                       ^
                                                     dashboard (Next.js, in the browser)
```

| Part | Folder | What it does | Locally |
|---|---|---|---|
| Backend | `backend/` | Logins, cameras, people and time totals. It relays live data between the worker and the browsers | http://127.0.0.1:8765 |
| Worker | `worker/` | Reads the video and runs the YOLO11 body and object models. It tracks people, decides working / phone / idle / away, and recognises people who come back | Connects out to the backend |
| Dashboard | `frontend/` | The web pages | http://localhost:3000 |
| Database | | A SQLite file for development, or Postgres on Neon (as in production) | |

The worker always connects *out* to the backend, so it can run anywhere (your computer, Colab) without opening a port. The design is explained in [ARCHITECTURE.md](ARCHITECTURE.md).

## 2. What you need

| Tool | Version | Notes |
|---|---|---|
| Git | any recent | |
| Python | **3.13** | From python.org. On Windows, keep "py launcher" ticked in the installer. Colab uses 3.12, and the code works with both |
| Node.js | **20.9 or newer** | Next.js 16 needs it. Tested with 24 |
| Disk | about 2.5 GB | Measured on a fresh setup: worker environment 1.5 GB (mostly PyTorch, for the model export), dashboard packages 0.5 GB, models 0.15 GB, backend 0.08 GB. Plus the sample videos and pip's download cache |

No GPU is needed:
- **Intel laptop:** the worker uses the built-in Intel GPU through OpenVINO, and falls back to the CPU.
- **NVIDIA GPU:** see [Optional extras](#10-optional-extras).

Check what you have:

```powershell
git --version
py -3.13 --version
node --version
```

If `py` is "not recognized", the Python launcher isn't on your PATH. Use the full path to Python 3.13 wherever this guide says `py -3.13`, for example:

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe" --version
```

## 3. Get the code

```powershell
git clone https://github.com/Daksh7565/tracker.git
cd tracker
```

Every command below starts in this folder, the repo root, unless it begins with `cd`. If your path has spaces, keep the quotes in commands that have them.

## 4. Backend

### 4.1 Python environment

```powershell
py -3.13 -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
```

This guide calls each environment's own `python` instead of activating it, so PowerShell's script policy never gets in the way.

### 4.2 Settings: `backend\.env`

Copy the template, then make two long random values (run the second line twice):

```powershell
Copy-Item backend\.env.example backend\.env
backend\.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Open `backend\.env` and fill it in:

| Key | Value | What it's for |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./dev.db` to start (see 4.3) | Where the data is kept |
| `JWT_SECRET` | the first random value | Signs dashboard logins |
| `WORKER_TOKEN` | the second random value | The worker's password. `worker\.env` needs the same value |
| `FRONTEND_ORIGIN` | `http://localhost:3000` | The only address allowed to call the backend from a browser |

`.env` files are never committed: `.gitignore` excludes them. Don't paste their contents into chats, issues or screenshots.

### 4.3 Database: SQLite or Neon

- **SQLite (recommended to start):** nothing to install.
  - With `sqlite:///./dev.db`, the commands in 4.4 create `backend\dev.db`, as long as you run them from the `backend` folder.
  - The tests use SQLite too.
  - `.db` files are never committed, because they hold logins and people data.
- **Neon Postgres (like production):**
  - Ask the project owner for access, or make your own free Neon project.
  - Use a branch of your own, for example `dev-yourname`, so you don't share data with others.
  - On that branch, click **Connect** and copy the pooled connection string into `DATABASE_URL` as it is. The app adds the driver part itself.
  - Never point your local backend at the `production` branch: the deployed backend uses it ([DEPLOY.md](DEPLOY.md)).

### 4.4 Create the tables and your login

```powershell
cd backend
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m app.cli create-admin --email you@example.com
cd ..
```

- **`alembic upgrade head`** creates the tables, or brings them up to date. Run it again whenever a pull adds a file under `backend\migrations\versions\`.
- **`create-admin`** asks for a password twice: 12 characters or more. Use your own email. To change the password later, run it again with `--reset-password`.

### 4.5 Run it

Open a new PowerShell window in the repo root:

```powershell
cd backend
.venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8765 --reload
```

Leave the window open. Check it:
- http://127.0.0.1:8765/api/health shows `{"ok":true}`.
- The API is described at http://127.0.0.1:8765/docs.
- With `--reload`, the backend restarts when you save a backend file. A restart ends any running session, and the worker reconnects by itself.

### 4.6 Tests

```powershell
cd backend
.venv\Scripts\python -m pytest
cd ..
```

These use their own throwaway SQLite file, so they never touch your database.

## 5. Worker

### 5.1 Python environment

```powershell
py -3.13 -m venv worker\.venv
worker\.venv\Scripts\python -m pip install -r worker\requirements.txt
worker\.venv\Scripts\python -m pip install -e worker
```

The first install brings in OpenCV, ONNX Runtime, OpenVINO and SciPy. The second makes the worker's code importable by the scripts in `scripts\`.

### 5.2 Models

The model files aren't in git: they're large, and they come from their makers under their own licences.

**a) YOLO11 body and object models,** exported to ONNX. This needs Ultralytics and PyTorch, once:

```powershell
worker\.venv\Scripts\python -m pip install -r scripts\requirements-export.txt
worker\.venv\Scripts\python scripts\export_models.py --sizes s
```

- **Which size:** `s` is what the worker uses on a laptop. With an NVIDIA GPU it uses `m`, so add it: `--sizes s m`. With no `--sizes`, it makes `n`, `s` and `m`.
- **Shortcut:** copy the `.onnx` files from a teammate into `worker\weights\` and skip both commands. PyTorch is only needed to export.

**b) Face models** (YuNet and SFace, from OpenCV Zoo, about 39 MB):

```powershell
worker\.venv\Scripts\python scripts\download_face_models.py
```

`worker\weights\` should now hold `yolo11s-pose.onnx`, `yolo11s.onnx`, `face_detection_yunet_2023mar.onnx` and `face_recognition_sface_2021dec.onnx`.

**Licences:**
- YOLO11 is AGPL-3.0, from Ultralytics. It is accepted for internal use ([ARCHITECTURE.md](ARCHITECTURE.md)).
- YuNet is MIT; SFace is Apache 2.0.

### 5.3 Sample videos

The test clips are free Pexels videos, listed in [samples/SOURCES.md](../samples/SOURCES.md). They aren't committed. To download all seven:

```powershell
cd samples
$files = "8449543-hd_1920_1080_25fps", "14084529-hd_1920_1080_25fps", "7581202-hd_1920_1080_30fps", "8201293-hd_1920_1080_25fps", "6773475-hd_1920_1080_30fps", "3253209-hd_1920_1080_25fps", "9883925-hd_1920_1080_30fps"
foreach ($f in $files) { $id = $f.Split("-")[0]; Invoke-WebRequest "https://videos.pexels.com/video-files/$id/$f.mp4" -OutFile "pexels-$f.mp4" }
cd ..
```

They're for internal testing only. The Pexels licence doesn't allow publishing them with people shown in a bad light, so don't share annotated versions.

### 5.4 Settings: `worker\.env`

```powershell
Copy-Item worker\.env.example worker\.env
```

| Key | Value | What it's for |
|---|---|---|
| `BACKEND_URL` | `http://127.0.0.1:8765` | Where the backend is |
| `WORKER_TOKEN` | the same value as in `backend\.env` | Proves it's your worker |
| `WORKER_ID` | a name for your machine, e.g. `laptop-yourname` | Shown on the dashboard |
| `VIDEO_DIR` | `../samples` | Where camera video paths are looked up, relative to `worker\` |
| `MODEL_SIZE`, `RUNTIME` | leave `auto` | An NVIDIA GPU gets the `m` models. Otherwise the worker uses `s` on the Intel GPU (OpenVINO) or the CPU |

### 5.5 Run it

With the backend running, open another window in the repo root:

```powershell
cd worker
.venv\Scripts\python -m service
```

The log shows the runtime and models it loaded, the videos and cameras it found, and that it connected. Leave it running; Ctrl+C stops it.

Options override `worker\.env`:
- `--backend-url`, `--worker-id`;
- `--size n|s|m`, `--runtime`;
- `--no-faces`.

See `.venv\Scripts\python -m service --help`.

### 5.6 Tests

```powershell
worker\.venv\Scripts\python -m pytest worker\tests
```

## 6. Dashboard

Open a third window in the repo root:

```powershell
cd frontend
npm ci
npm run dev
```

- **`npm ci`** installs exactly the versions in `package-lock.json`. Run it again when a pull changes that file.
- **Open the dashboard at http://localhost:3000.** It must be this exact address: the backend accepts only what `FRONTEND_ORIGIN` says, so `http://127.0.0.1:3000` is refused.
- **Log in:** the Home page explains the tracker; **Log in** leads to the dashboard. Use the admin from 4.4.
- **Backend address:** the dashboard talks to `http://127.0.0.1:8765`, unless `NEXT_PUBLIC_API_URL` says otherwise.

## 7. Try it end to end

1. The top bar says **Worker connected**.
2. **Cameras** → **Add camera** → **Video file** → pick `pexels-8449543-hd_1920_1080_25fps.mp4` → name it `Desk A` → save.
3. **Live** → **Start** on Desk A. Within a few seconds you see:
   - the LIVE preview, with a box on each person;
   - each person's state and timer under **In view**;
   - the frame rate, in the top bar and on the preview.
4. **People** and **Overview** fill in as time is recorded. Press **Stop** on the Live page when done.

The other camera types:
- **Live camera:** a webcam on the worker's computer, picked from a menu.
- **Phone camera:** the camera of the device that presses Start. A computer's browser allows its camera on `localhost`. A phone allows it only on an `https://` site, so phones use the deployed dashboard.

The README has more on each.

## 8. Day to day

Three windows, each from the repo root:

```powershell
cd backend; .venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8765 --reload   # 1: backend
cd worker; .venv\Scripts\python -m service                                                       # 2: worker
cd frontend; npm run dev                                                                         # 3: dashboard
```

After `git pull`:

| If this changed | Run |
|---|---|
| `backend\migrations\versions\` | `cd backend; .venv\Scripts\python -m alembic upgrade head` |
| `backend\requirements.txt` or `worker\requirements.txt` | the `pip install -r` line from 4.1 or 5.1 again |
| `frontend\package-lock.json` | `cd frontend; npm ci` |
| anything under `worker\` | restart the worker (Ctrl+C, then start it again): it doesn't reload by itself |

## 9. Before you push

| Check | Command |
|---|---|
| Backend tests | `cd backend; .venv\Scripts\python -m pytest` |
| Worker tests | `worker\.venv\Scripts\python -m pytest worker\tests` |
| Dashboard lint and types | `cd frontend; npm run lint; npx tsc --noEmit` |
| Browser tests (Playwright) | Need the three parts running and an admin login; see the README's "Dashboard" section and the ones after it |

**What never goes into git** (`.gitignore` covers all of these, but check `git status` before you commit):
- `.env` files;
- videos (`samples\`);
- model files (`worker\weights\`);
- `outputs\`, which can hold face galleries: biometric data;
- local databases (`*.db`).

**The repo is public.** Secrets belong only in `.env` files and in Render's settings.

## 10. Optional extras

- **Worker on Colab** (free GPU): [notebooks/colab_worker.ipynb](../notebooks/colab_worker.ipynb), explained in the README's "Worker service" section.
- **Deploying** to Render and Neon: [DEPLOY.md](DEPLOY.md).
- **An NVIDIA GPU on your own computer** is untested. The worker would need `onnxruntime-gpu` in place of `onnxruntime`, as the Colab notebook installs, plus a matching CUDA setup.

## 11. When something goes wrong

| What you see | Why, and what to do |
|---|---|
| `py` is not recognized | The Python launcher isn't on PATH. Use the full path to `python.exe` (section 2) |
| Dashboard: login fails, or the console shows a CORS error | The page's address must match `FRONTEND_ORIGIN` exactly: use http://localhost:3000. After changing `backend\.env`, restart the backend |
| Top bar: **Worker not connected** | Is the backend running? Is `BACKEND_URL` right? The worker's log names the problem. "backend refused the connection (HTTP 401): check WORKER_TOKEN" means the two `WORKER_TOKEN` values differ |
| Errors about missing tables or columns after a pull | Run `alembic upgrade head` (section 8) |
| Worker stops with "…yolo11s-pose.onnx not found; run scripts/export_models.py first" | Export or download the models (5.2). The size must match what the worker picks: `s`, or `m` on NVIDIA |
| Port 8765 is already in use | Another backend is running. Stop it, or use another port, and set `BACKEND_URL` and `NEXT_PUBLIC_API_URL` to match |
| Worker below 5 frames a second | Try `--size n`, which misses some phones. Speed work is tracked in [Open.md](../Open.md), task 2 |
| **Live camera** menu is empty | It lists the cameras on the worker's own computer. Colab has none |
| A phone says the camera is blocked | Phones allow the camera only on `https://`. Use the deployed dashboard |

## On macOS or Linux

Untested. The same steps, with these differences:
- Python is `python3.13`, and each environment's Python is `.venv/bin/python`, not `.venv\Scripts\python`.
- Use `cp` instead of `Copy-Item`, and `/` instead of `\`.
- For the sample videos, use `curl -L -o pexels-<name>.mp4 https://videos.pexels.com/video-files/<id>/<name>.mp4` for each file in 5.3.

For example:

```bash
python3.13 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
```

The backend and the worker do run on Linux: on Render and on Colab.

## What was checked

On 2026-12-07, every step from section 3 to section 6 was followed on a fresh clone of the GitHub repo, by a script, on Windows 11. That covered:
- the backend on SQLite;
- the worker with the `s` models;
- a 20 s session on a sample clip, started through the API.

All of it passed:

| Step | Result | Time |
|---|---|---|
| Clone (commit 86354cd) | ok | 2 s |
| Backend: environment and install | ok | 2 min 20 s |
| Backend: tables on SQLite, admin login, tests | ok, all tests pass | 31 s |
| Worker: environment and install, `pip install -e worker` | ok | 3 min 35 s |
| Model export: Ultralytics and PyTorch install | ok | 6 min 40 s |
| Model export: `export_models.py --sizes s` | ok | 43 s |
| Face models | ok | 28 s |
| One sample video from Pexels (5.3) | ok | 18 s |
| Worker tests | ok, all pass | 30 s |
| Backend running, worker connected | ok: Intel GPU (`ov-gpu`), `yolo11s`, the video listed | |
| A 20 s session through the API: add camera, start, stop | ok: 9.4 frames a second; ended as "stopped"; 2 people recorded with their working time | 20 s |
| Dashboard: `npm ci`, `npm run build`, `npm run lint` | ok | 2 min 6 s, 41 s, 35 s |

**Found while checking:** on this laptop, `py` wasn't on the PATH of the shell used, though Python 3.13 was installed. That's why section 2 gives the full-path fallback.

Not checked:
- clicking through the dashboard by hand on that clone (the build and lint were checked);
- Neon as the database for a new developer;
- macOS and Linux;
- an NVIDIA GPU on a developer's own computer.
