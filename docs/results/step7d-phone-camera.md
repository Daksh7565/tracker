# Step 7d results: the phone as a camera

Built and tested on the laptop 2026-12-07. Test setup:
- **Backend:** a separate copy on port 8766, started with `python -m app.serve` (as on Render), on a throwaway SQLite database. Neon was not touched.
- **Worker:** the laptop worker v0.9.0 (Intel GPU through OpenVINO, `s` models). Its camera listing was blocked, so it reported no cameras, like Colab.
- **Dashboard:** the static build on port 3001, opened at phone size (390 × 844).
- **Camera:** Chromium's fake camera, playing a Pexels office clip at 1280 × 720. No real camera was switched on.

**Summary:**
- **A phone camera works end to end.** You add a "Phone camera" on the Cameras page and press Start on the phone. The phone's browser sends its camera to the worker, through the backend. The worker can be on the laptop or on Colab, and needs no camera of its own.
- **Measured:** the dashboard sent exactly 10 pictures a second, 54 KB each (960 × 540). The worker processed them at 10.1 a second.
- **It ends cleanly:**
  - **Stop** lets go of the phone's camera.
  - **Closing the page** ends the session 10 s later, saying "camera 'E2E Phone' stopped sending pictures (keep its page open, with the screen on)".
- **Less data on Render:** preview pictures now go only to a Live page that is on screen. On the Live page, 17–18 arrived in 3 s. On the People page, none arrived in 4 s, while tracking carried on.
- **Still to come:**
  - your try on your phone, against Render, with the laptop worker and with Colab;
  - running migration 0004 on Postgres (see below).

## What was decided before building

| # | Question | Decision |
|---|---|---|
| 1 | Go ahead as step 7d | Yes, after the deploy |
| 2 | How a phone camera is added | **A:** as a camera on the Cameras page, named by you. The device that presses Start sends the pictures |
| Earlier | Picture size | **A:** 960 px (here: the longer side at most 960 px, so a phone held upright isn't made bigger) |
| Earlier | Preview pictures | **A:** only to a Live page that is on screen |

## What changed

**Backend**
- **Camera type.** A fourth source type, `browser` ("Phone camera"), whose `source_uri` is the side it starts with, `back` or `front`. Migration 0004 allows it.
- **A new link, `/ws/camera`.** The dashboard that pressed Start sends JPEG pictures on it. The backend keeps only the newest, and sends it to the worker when the worker asks (`next_frame`), prefixed with the session's 16-byte ID. So the worker is never sent more pictures than it uses, which matters for Render's 5 GB.
- **One sender per camera.** A second device pressing Start on the same camera takes over, and the first is told why. When the session ends, the link is closed and the dashboard lets go of the camera.
- **Workers say what they can do.** A worker's `hello` now lists `features`. The backend refuses to start a phone camera on a worker without `browser`, with "The connected worker is too old for browser cameras. Update it (git pull) and start it again."
- **The data saver.** Preview pictures go to a dashboard tab only while it says its Live page is on screen.

**Worker** (v0.9.0)
- **A new source for phone cameras.**
  - It asks for the next picture as it takes one, so the next is on its way while this one is processed.
  - It asks again after 1 s with nothing, in case a request was lost in a reconnect.
  - With no picture for 10 s, it ends the session with the message above.
- **Previews:** the longer side is at most 640 px. A picture from a phone held upright is no longer enlarged to 640 px wide.

**Dashboard**
- **Cameras page:**
  - "Phone camera" is a source choice, with Back camera / Front camera and a short explanation;
  - on a phone, the four source choices sit two by two.
- **Live page:**
  - Start on a phone camera asks for this device's camera first, so saying no starts nothing;
  - while sending, a strip says "This device is sending its back camera. Keep this page open, with the screen on.", with a "Use front camera" button;
  - tracking carries on while you move to other pages;
  - the screen is kept on while sending, where the browser allows it.
- **Camera errors in words:** a refused camera, no camera, a camera in use, or a page that isn't `https://`.
- **Fixed on the way:** on a phone, while tracking, the top bar's two pills overlapped ("Worker conn" ran into "Trackin…"). The tracking pill was meant to be hidden on phones since the redesign, but a clash between two style rules kept it showing.

## Tests

| What | Result |
|---|---|
| Backend unit tests | 46 pass (41 before). New: the back/front check, the too-old worker, newest-only pictures to the worker, the camera link only for a running phone camera, a second device taking over, and no preview frames until asked |
| Worker unit tests | 76 pass (71 before). New: the phone source (asks per picture, keeps the newest, skips a broken picture, asks again, ends after 10 s), the client passing on only its session's pictures, and the preview size |
| Migration 0004 on SQLite | Up, down to 0003 and up again: one source-type check each time, with the right types, and the camera-name index kept |
| Browser test `phone-camera.spec.ts` (new, phone size) | Pass: add, start, preview with boxes, other pages, front camera, stop, page closed |
| Browser test `dashboard.spec.ts` (desktop and phone width) | Pass: video files still show their preview on the Live page |
| Browser test `camera-list.spec.ts` | Pass (the laptop worker listed its cameras; none was switched on) |
| Type check, lint | Clean for the new code. Ruff still reports the same few findings in these files as before today |

**Found by testing, and fixed:** on SQLite (used only by the migration test), migration 0002 had left the oldest source-type check in place. So the test database would have refused `device` cameras, and now `browser` too. Migration 0004 now removes every source-type check and adds one. The migration test checks for exactly one, so this can't slip back in. Postgres was never affected: 0002 drops the old check by name there, and your device cameras on Neon `dev` work.

## Data on Render's free plan

Measured on the clip; a real phone's pictures are likely bigger (more sensor noise).

| While tracking a phone camera | Per hour |
|---|---|
| Pictures, Render → worker (54 KB × 10 a second) | about 1.9 GB |
| Preview, Render → a phone with the Live page on screen (about 6 a second here) | about 0.5 GB |
| Both | about 2.4 GB, so about 2 hours from the 5 GB a month |

Pictures from the phone to Render don't count. On mobile data they do use the phone's own data: about the same 1.9 GB an hour.

## Not tested

- **A real phone**, in Chrome on Android or Safari on an iPhone: the camera, permission prompts, keeping the screen on, and a phone held upright. The fake camera was landscape.
- **Over the internet:** the Render site, the delay from phone to worker and back, and mobile data.
- **Colab** with a phone camera. The stand-in worker had no cameras, as on Colab, but ran on the laptop.
- **Migration 0004 on Postgres.** Docker wasn't running, so there was no local Postgres to try it on. It uses the same drop-by-name code as 0002, which worked on Neon. If it fails on Render, the new backend won't start and Render keeps the previous one running.
- **A screen reader** on the new strip and form.
