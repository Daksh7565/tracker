# Step 7b results: live cameras, and which worker ran each session

Built and tested on the laptop 2026-12-05. Test setup:
- **Backend:** a separate copy on port 8766, using the Neon `dev` database.
- **Worker:** the laptop worker v0.8.0 (Intel GPU through OpenVINO, `s` models).
- **Dashboard:** the static build, served on port 3001.

**Summary:**
- **Live cameras.** A camera plugged into the worker's computer can now be tracked: a webcam, a phone camera app such as Iriun, or OBS Virtual Camera. The worker reports its cameras by name, and the Cameras page offers them in a menu.
- **A camera that stops is noticed.** If a live camera sends no pictures, or the same picture, for 10 s, the session ends with "camera '…' stopped sending pictures".
- **Each session records which worker ran it**, for example "Ran on laptop (ov-gpu, yolo11s)".
- **A replaced worker now stops.** Before, two workers (say Colab and the laptop) kept knocking each other off the backend. Now the older one stops and says why.
- **All four were checked** with an automated browser test and the live run described below, using OBS playing a stock clip. No real camera was switched on.
- **Still to come:** your own try with the laptop webcam and with Iriun.

## What was decided before building

| # | Question | Decision |
|---|---|---|
| 1 | Where the camera is | **A:** plugged into the worker's computer; the worker opens it directly |
| 2 | OBS | **A:** through OBS Virtual Camera, which looks like any other camera |
| 3 | How to pick a camera | **A:** the worker reports its camera names; the Cameras page offers a menu (typing a name still works) |
| 4 | When the camera stops | **A:** retry for 10 s, then end the session with "the camera stopped sending pictures" |
| 5 | How to test | **A:** OBS Virtual Camera playing a sample clip on loop, so no real camera is switched on |

## What changed

**Backend**
- **Camera type.** Cameras have a third source type, `device`: a camera on the worker's computer, stored by its name, e.g. `OBS Virtual Camera`.
- **Sessions.** Each session saves `worker_id` and `worker_device`.
- **Migration.** `0002_live_cameras` adds both. It is already applied to Neon `dev`.
- **Messages.** The worker's `hello` carries its camera names, and a new `devices` message sends them again when they change. The backend passes them to browsers in `status`.
- **A replaced worker.** When a newer worker connects, the older one is closed with code 4000 and the reason "replaced by worker <id>".

**Worker (v0.8.0)**
- **Listing cameras.** Cameras are listed with `cv2-enumerate-cameras`, a small pure-Python package (MIT licence). On Windows it uses DirectShow. Two cameras with the same name become "Name" and "Name (2)". Without the package, the worker reports no cameras and carries on. That is the case on Colab, which has no camera.
- **Opening a camera.** A camera is opened by name when Start arrives, asking for 1280 × 720.
- **Errors when opening.** Each has a plain message:
  - the camera isn't connected (the message lists the ones that are);
  - another app is using it;
  - it opens but sends no pictures.
- **Live cameras are read as they come.** A live camera is read at the worker's rate (`process_fps`, 10). A video file is played at real speed, as before.
- **When a live camera stops.** If it sends nothing, the worker reopens it for up to 10 s. If it sends the same picture for 10 s, the session ends with an error.
  - Why the second rule: OBS Virtual Camera doesn't stop when OBS closes. It switches to a still placeholder picture. So for OBS the error message adds "in OBS, click Start Virtual Camera".
- **Stopping when replaced.** A worker closed with code 4000 stops instead of reconnecting. It logs: "another worker is connected to the backend now, so this one has stopped. Stop the other worker first, then start this one again."

**Dashboard**
- **Cameras page.** A new form choice next to Video file and RTSP: "Live camera", with a menu of the worker's cameras. In the camera list:
  - each source has a tag: File, Camera or RTSP;
  - a camera the worker doesn't have right now shows "Not connected to the worker's computer now".
- **Live page.**
  - A live camera's preview has a red LIVE tag.
  - The camera list says "Live camera · <name>".
  - The replay option applies only to video files, and is shown only if there are some.
  - The last-run line ends with "Ran on <worker> (<runtime, model>)".

## The tests

**Unit tests.** Backend: 36 pass. Worker: 71 pass. New tests cover:
- the new message fields and the camera type;
- starting a camera by name;
- `worker_id` saved per session;
- reading a live camera at its rate, reopening it, giving up on it, and spotting a still picture (with a stand-in camera);
- listing cameras with duplicate names;
- a replaced worker stopping (with a stand-in server).

**Checking OBS first.** With OBS playing the clip, the worker's own code read 30 frames in 1.0 s from "OBS Virtual Camera", at 1280 × 720, and 25 of the 30 were different. With OBS closed, every frame was the same 640 × 480 placeholder, which is what the "same picture" rule catches.

**Browser test** (`frontend/e2e/live-camera.spec.ts`, Playwright driving Chromium). OBS played the stock clip `pexels-3253209` on loop through its Virtual Camera.

1. Log in.
2. On Cameras, add "E2E Live" as a Live camera, picked from the worker's menu. The list shows its Camera tag and no "Not connected" warning.
3. On Live, Start it. It checks:
   - the LIVE tag and the preview appear;
   - a person appears under "In view", and their timer ticks;
   - the API says the session ran on `laptop`.
4. Close OBS (`taskkill`).
5. The session must end. It checks:
   - the page shows "Last run: E2E Live ended with an error: camera 'OBS Virtual Camera' stopped sending pictures … Ran on laptop (ov-gpu, yolo11s).";
   - the LIVE tag is gone;
   - the API agrees (`end_reason: error`).

**Results:**
- It passed in 41 s. It also passed when re-run with the camera already added (35 s).
- The step 7 tests (the full flow, and the phone width) also passed again.
- The two tests that watch for page errors (the full flow and this one) saw none.
- In the worker's log, the error came 17 s after the session started. OBS was closed a few seconds into the session, so that is about 10 s after OBS closed.
- The dashboard showed 10.0 fps. The worker's `process_fps` was 30 at the time (you had raised it from 10), and the camera delivered 30 pictures a second. So about 10 seems to be what the laptop manages for the whole pipeline: pose, phone detection, faces and the preview. That is one reading from a screenshot, not a proper measurement.

**Replaced worker, live.** With the laptop worker connected, a second worker (`laptop-2`) was started against the same backend. The first logged "replaced by worker laptop-2: … this one has stopped" and exited. It did not reconnect.

Screenshots are in `outputs/step7b/` (not in git, because they show the Pexels clip).

## Problems found and fixed

1. **The migration failed on Neon.** Migration 0001 had created the camera-type check under a doubled name, `ck_cameras_ck_cameras_source_type`, so dropping it by its expected name failed. Postgres rolled the attempt back, so nothing was half-done. 0002 now looks the check up by its real name.
2. **A missing full stop** between the error and "Ran on laptop" on the Live page.
3. **The test couldn't run `taskkill`** from Node under Git Bash. Giving the full path, `C:\Windows\System32\taskkill.exe`, fixed it. This was the test's setup, not the dashboard.

## Not tested

- **A real webcam or Iriun.** Neither was switched on, on purpose. Both are listed by the worker, so they should work the same way as OBS. Please try one.
- **A camera unplugged mid-session.** When pictures stop coming, the worker tries to reopen the camera, then gives up. This was tested only with the stand-in camera. Closing OBS tested the "same picture" rule instead.
- **Cameras on macOS and Linux**, RTSP cameras, and the worker v0.8.0 on Colab.
- **`npm run dev`.** The tests ran against the static build only.
- **Undoing migration 0002 on Neon** (`alembic downgrade`): not run. The migration test undoes every migration on SQLite only.

## Noted for the redesign

- The sidebar still says "Phase 1 · video files".
- On the Live preview, the top bar (camera name, timer) covers the worker's box labels when a person is near the top of the picture.

## Cleanup

Everything the test made was removed afterwards:
- the three E2E cameras, with their time and the test person seen only on them;
- the temporary admin and its password file.

The database is back to Desk A, Person 1 and Person 2. OBS's settings were restored from a backup (checked byte for byte), and its test profile and scene were deleted.
