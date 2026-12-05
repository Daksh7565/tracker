# Step 5 results: backend

Built and tested 2026-12-04: FastAPI + SQLAlchemy 2 + Alembic + psycopg 3, Python 3.13. The tables are on the Neon `dev` branch (Postgres 18.7).

**Summary:**
- The backend has the admin login, cameras with Start/Stop/switch (one at a time), the worker WebSocket, idempotent saving, the dashboard API and the live relay to browsers.
- 33 automated tests pass, 4 runs out of 4.
- A fake worker passed end to end on Neon: a 40 s session with a dropped connection, a reconnect and duplicate messages. Every total it read back matched what it sent, to 0.1 s.
- Away is capped at 30 minutes per absence, as decided after step 4.

## The fake-worker test on Neon

`scripts/fake_worker.py` plays the worker over the real WebSocket, while the backend runs on the laptop against Neon `dev`.

The script:
1. Two people and one unidentified track change state on a fixed script.
2. At 45% of the run it drops the connection for 3 s and keeps working offline.
3. It reconnects, re-sends what wasn't acknowledged, and re-sends two messages that already were.
4. At the end it stops the camera through the admin API and reads the totals back.

Second run, after the fix below:

| Who | State | Sent (s) | Stored (s) |
|---|---|---|---|
| Person 3 | working | 26.8 | 26.8 |
| Person 3 | phone | 14.0 | 14.0 |
| Person 4 | working | 12.0 | 12.0 |
| Person 4 | idle | 16.0 | 16.0 |
| Person 4 | away (still away at Stop) | 12.7 | 12.7 |
| Unidentified | idle | 20.0 | 20.0 (+ the earlier run's time the same day) |

- The gallery carried over: the two people from the first run were sent back with `start`, so the new people were numbered 3 and 4.
- All messages were acknowledged, none refused, and the session ended as `stopped`.
- After the test, the fake camera, its 3 sessions, 21 segments and 6 fake people (with their fingerprints) were deleted with `purge-camera`. The temporary admin was deleted too. **Neon `dev` now holds the empty tables only.**

## Bugs found by the Neon run, and fixed

1. **A re-sent message was refused.** After the reconnect, the old connection was still saving a segment when its re-sent copy arrived on the new one. Both tried to insert the same row; the second got a unique-key error and was refused for good, so it would have been lost.
2. **The live view waited on the database.** Each message was saved before the next one was read, so preview frames queued up behind slow saves.

**Fix for both:** one saver queue. Person and segment messages (and `started` / `video_ended` / `error`) are saved one batch at a time, in arrival order, with one transaction per batch. Live state and preview frames skip the queue. Nothing can write the same row twice at once, and the database speed no longer touches the live view. A test now sends a burst with duplicates and a bad message in the middle.

## Speed

| Measure | Value |
|---|---|
| One database round trip, laptop → Neon (Ohio) | 227 ms |
| Save + acknowledge per message, backend on the laptop | 3.7–5.4 s median |
| Live message, worker → backend → browser, during the same run | 2 ms median, 3 ms max |
| Preview frames relayed | 91 of 91 |

Saving is slow only because the backend ran in India and the database is in Ohio: a batch needs about 9 round trips. On Render the backend sits next to Neon in Ohio, where a round trip is about 1–2 ms, so a batch should take around 20 ms. **That is an estimate; it is measured in step 9.**

While the backend runs on the laptop (steps 6 and 7), each dashboard request will take about 1–2 s for the same reason.

## Choices I made (open to change)

| Choice | Why |
|---|---|
| Local port **8765** | 8000 and 8001 are already used by other programs on this laptop |
| The person's current state is **worked out from open segments**, not stored in `persons` | It can never go stale, e.g. after a crash |
| `sessions` gained `status`, `last_heartbeat_at` and `error`; `end_reason` gained `error` | Show "starting" vs "running"; end a lost session at its last sign of life after a backend restart; show why a video failed to open |
| The newest worker connection wins | A Colab reconnect can leave a half-dead old socket |
| A worker that says `hello` without a session ends the running session as `worker_lost` | It restarted and lost its state; the admin starts again |
| Data that arrives after a session ended is kept only up to the end | The session's end is what the dashboard shows |
| The browser logs in on the live WebSocket with its first message, not in the URL | Tokens in URLs end up in server logs |
| The day is cut in the **browser's** timezone (`?tz=`) | "Today" is the office's day, wherever the server runs |
| Active % = working ÷ (working + phone + idle + away) | Away counts as inactive, as designed |
| The heartbeat is written to the database at most every 15 s | Only needed after a backend restart; saves Neon work |
| `.env` may keep Neon's `postgresql://` string as it is | The app adds `+psycopg` itself |

## Tests

33 tests in `backend/tests`, on a throwaway SQLite file. They need no Neon and no `.env`.

- **Login (6):** wrong password and unknown email look the same; expired and forged tokens are refused; every API route needs a login except `/api/health`.
- **Time (7):**
  - days in a timezone, including a 23-hour daylight-saving day;
  - a segment crossing midnight is split between the two days;
  - open segments count up to now;
  - away is capped at 30 min;
  - daily totals;
  - the overview.
- **Migration (1):** `alembic upgrade` builds exactly what the models describe, and `downgrade` removes it. On Neon the same comparison, column types included, found no differences.
- **Worker and cameras (19):**
  - the worker token is checked, and the first message must be `hello`;
  - a whole session: people, segments, thumbnail, Stop, then the gallery and numbering carry on into the next Start;
  - switching cameras;
  - late identification moves time to the person; `person_updated` replaces fingerprints;
  - 9 kinds of bad message are refused with a reason;
  - a burst with duplicates;
  - data after a session's end is dropped;
  - reconnect and resume; reconnecting to an ended session gets `stop`;
  - a restarted worker; no heartbeat for 60 s;
  - `video_ended`, and a worker error;
  - a newer worker replaces an older one;
  - browser login, status, live state and frames.

## Known limits and not tested yet

1. **Not deployed yet.** Render (and the speed there) is step 9. Neon's cold start after idling is untested; connections are checked before use, so the first request after a pause should only be slower.
2. **One backend instance only.** The hub (worker connection, running session, browsers) lives in memory. That fits Render's single instance, but it can't be scaled out as it is.
3. **No limit on login attempts.** That's fine for an internal tool with a long password; add one before the dashboard is public.
4. **RTSP camera passwords** (phase 2) would sit in `cameras.source_uri` in plain text. Move them to a secret store before connecting real cameras.
5. **The real worker doesn't speak this protocol yet.** That is step 6.

## You need to do

Create your admin login, from `backend\`:

```powershell
.venv\Scripts\python -m app.cli create-admin --email YOUR-EMAIL
```

It asks for a password twice; nothing is printed. I generated `JWT_SECRET` and `WORKER_TOKEN` into `backend\.env` without displaying them.

## Code

| File | What it does |
|---|---|
| `backend/app/main.py` | The app: CORS, routes, the two WebSockets, the heartbeat watchdog |
| `backend/app/hub.py` | Worker and browser connections, Start/Stop/switch, the saver queue, worker-lost detection |
| `backend/app/store.py` | Database writes: sessions, the gallery, idempotent person and segment saving |
| `backend/app/reports.py` | Time per day and timezone, open segments, the away cap |
| `backend/app/routes/` | REST: `auth`, `cameras`, `people` (people, timeline, daily, overview, thumbnail), `status` (health, status, sessions) |
| `backend/app/models.py` | The six tables |
| `backend/app/schemas.py` | REST shapes and the worker messages |
| `backend/app/cli.py` | `create-admin`, `delete-user`, `purge-camera` |
| `backend/migrations/` | Alembic; `0001_initial` creates the tables |
| `scripts/fake_worker.py` | The end-to-end test above |
