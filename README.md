# Office Activity Tracker

Watches an office camera, works out whether each person is working, on their phone, idle or away, and logs how long. A web dashboard shows each person's active and inactive time. Phase 1 runs on office video files.

- [Architecture, tech stack and workflow](docs/ARCHITECTURE.md)
- [Phase 1 build plan](docs/PLAN.md)

## Layout

| Folder | Holds |
|---|---|
| `docs/` | Design and plan |
| `worker/` | Vision pipeline: models, tracker, activity rules, face re-ID, service |
| `backend/` | FastAPI app, database models, migrations |
| `frontend/` | Next.js dashboard (plan step 7) |
| `notebooks/` | Colab notebook for the GPU worker (plan step 6) |
| `scripts/` | Model export, speed test, offline runs |
| `samples/` | Test videos (not committed; see `samples/SOURCES.md`) |

## Setup (Windows, PowerShell, from this folder)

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

Results of each step are in `docs/results/`.
