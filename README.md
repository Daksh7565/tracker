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

Needs Python 3.12 and Node.js.

```powershell
py -3.12 -m venv worker\.venv
worker\.venv\Scripts\python -m pip install -r worker\requirements.txt -r scripts\requirements-export.txt

py -3.12 -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
```

Then copy `worker\.env.example` to `worker\.env` and `backend\.env.example` to `backend\.env`, and fill them in.
