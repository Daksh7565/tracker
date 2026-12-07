# Deploy on Render (plan step 9)

The dashboard and the backend run on Render's free plan, and the database is the Neon `production` branch. The models still run on the laptop or on Colab: Render has no GPU, and its free plan has 512 MB of memory. Both workers connect to Render the same way they connect to the laptop backend now, so Colab no longer needs the Cloudflare tunnel.

| Part | Render service | Address |
|---|---|---|
| Backend (FastAPI) | `office-activity-tracker-api`, Web Service, free, Ohio | https://office-activity-tracker-api.onrender.com |
| Dashboard | `office-activity-tracker`, Static Site | https://office-activity-tracker.onrender.com |

Both are described in [`render.yaml`](../render.yaml) at the repo root. Render reads it when you create a Blueprint. The addresses above are what Render gives when the names are free. They were free on 2026-12-07. If Render adds a suffix, use the addresses it shows instead (step 4).

## Before you start

- **Push first.** Render builds from GitHub, so `render.yaml` and `backend/app/serve.py` must be pushed to `master`.
- **Secrets stay out of the repo.** You type them into Render's own form. Nothing secret is in `render.yaml`.

## 1. Neon: the production database

1. In the Neon console, open the project and go to **Branches**. Use the `production` branch, usually the project's default branch. If there isn't one, create a branch named `production`.
2. Click **Connect**, choose the `production` branch, and copy the connection string. Choose the same kind as the one in `backend\.env`, which is the pooled connection.

The branch can be empty. The backend creates the tables the first time it starts.

## 2. Render: create both services

1. In Render, click **New** → **Blueprint**, and pick the tracker repo. Render finds `render.yaml` and lists the two services.
2. Render asks for four values:

| Key | Value |
|---|---|
| `DATABASE_URL` | the Neon `production` connection string from step 1 |
| `WORKER_TOKEN` | the same value as in `worker\.env`, which is also your Colab secret. With the same token, the workers need no change apart from the address. |
| `FRONTEND_ORIGIN` | `https://office-activity-tracker.onrender.com` |
| `NEXT_PUBLIC_API_URL` | `https://office-activity-tracker-api.onrender.com` |

`JWT_SECRET` is made by Render, so you don't type it.

3. Click **Deploy Blueprint**. The first build takes a few minutes. When the backend starts, it updates the database (`python -m app.serve`), then serves.

## 3. Check the backend

Open https://office-activity-tracker-api.onrender.com/api/health. It should show `{"ok":true}`.

If the backend's deploy fails, open its **Logs** tab. If the log says "The database update failed, so the backend is not starting.", the database was reached but couldn't be updated: check `DATABASE_URL`. If the log shows something else, send it to me, but remove the connection string from it first.

## 4. If Render gave different addresses

The address is at the top of each service's page. If either differs from the table above:
1. On the **backend**, go to **Environment** and set `FRONTEND_ORIGIN` to the dashboard's real address.
2. On the **dashboard**, go to **Environment** and set `NEXT_PUBLIC_API_URL` to the backend's real address.
3. Deploy both again (**Manual Deploy** → **Deploy latest commit**). The dashboard has to be rebuilt, because the backend address is fixed into it when it is built.

## 5. Create your admin login on production

Render's free plan has no shell, so you do this from the laptop. Open a **new** PowerShell window and run:

```powershell
cd "C:\Users\Dell\Desktop\Project\Computer vision\backend"
$env:DATABASE_URL = Read-Host -MaskInput "Neon production connection string"
.venv\Scripts\python -m app.cli create-admin --email you@example.com
exit
```

- **Why it works:** `DATABASE_URL` typed in this window wins over the one in `backend\.env`, but only in this window.
- **Use your own email** in place of `you@example.com`. The command asks for a password of 12 or more characters.
- **Why `exit`:** it closes the window, so nothing else run there reaches production.

## 6. Open it on the phone

Open https://office-activity-tracker.onrender.com and log in. Production starts empty, so add the cameras again on the Cameras page.

To use the phone's own camera, add a **Phone camera** and press Start on the phone, with a worker connected (step 7). The phone asks to use its camera. Keep the page open with the screen on while it tracks. More is in the README's "Phone cameras" section.

## 7. Point a worker at Render

**Laptop.** `worker\.env` stays as it is. The address is given on the command line:

```powershell
cd "C:\Users\Dell\Desktop\Project\Computer vision\worker"
.venv\Scripts\python -m service --backend-url https://office-activity-tracker-api.onrender.com
```

**Colab.** The notebook's `BACKEND_URL` is already `https://office-activity-tracker-api.onrender.com`, so Run all. No tunnel is needed. It wakes the backend first, and prints Colab's round trip to it.

## The free plan's limits

- **Data: 5 GB a month.** That is how much Render sends out each month. With no card on file, Render pauses the free services for the rest of the month when it runs out. Estimates from pictures measured on the Pexels clips:
  - **The live preview:** up to about **0.75 GB an hour for each dashboard showing the Live page**. Since step 7d, a dashboard on another page, in a background tab or with the screen off gets no preview pictures.
  - **A phone camera:** about **1.9 GB an hour** more while it tracks, for its pictures from Render to the worker. Pictures from the phone to Render don't count, but on mobile data they use the phone's own data, about the same amount.
  - So an hour of a phone camera, watched on the Live page, is about 2.4 GB: about 2 hours a month in all.
  - **Local work doesn't use Render:** on the laptop, use http://localhost:3000 with the laptop backend.
- **Sleep.** After 15 minutes with no traffic, the backend sleeps. A connected worker keeps it awake. After a sleep, the first visit or worker connection waits about a minute.
- **No disk.** Nothing is kept on Render's own disk, and none is needed: everything is in Neon.
- **One process.** The backend must run as a single process, because the live link (worker, browsers, running session) is kept in its memory. `python -m app.serve` starts one.
- **No limit on login attempts.** The backend doesn't slow down repeated wrong passwords. It relies on a long password, which argon2 makes slow to guess.

## After it's set up

- **Updating.** Each push to `master` redeploys only what changed: the backend for changes under `backend/`, and the dashboard for changes under `frontend/`. The backend applies new database migrations when it starts. If a migration fails, the new backend doesn't start, and Render keeps the old one running.
- **After an update with worker changes** (such as step 7d), restart the laptop worker, or run the Colab notebook again, so the worker has the new code. A worker older than 0.9.0 can't run phone cameras, and the dashboard says so.
- **A redeploy during tracking.** The worker reconnects to the new backend, the same as when the laptop backend restarts. This is untested on Render.
- **Local work is unchanged.** The laptop backend (`dev` branch, port 8765) and `npm run dev` (port 3000) work as before. Never start the laptop backend with the production `DATABASE_URL` while Render is running: both would pick up the same running session.
