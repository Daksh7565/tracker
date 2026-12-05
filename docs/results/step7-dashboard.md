# Step 7 results: dashboard

Built and tested on the laptop 2026-12-05.
- **Backend:** a separate copy on port 8766, using the Neon `dev` database.
- **Worker:** the laptop worker (Intel GPU through OpenVINO, `s` models).
- **Dashboard:** the static build, served on port 3000.

**Summary:**
- The dashboard is in `frontend/`. It has these pages: Login, Live, People, Person detail, Overview, Cameras, and "Coming soon" pages for Alerts and AI summaries.
- **Step 7's "done when" is met**, as checked by an automated browser test (Playwright driving Chromium). Clicking Start showed the live preview and the timers ticking. Switching cameras worked. People, a person's page and Overview showed the same numbers as the API.
- The test found 7 problems in the dashboard, and all are fixed. The worst was a Next.js bug on Windows that could leave a page blank after clicking a link.
- **Still to come:** your own click-through, a real phone, and browsers other than Chromium.

## What was decided before building

| # | Question | Decision |
|---|---|---|
| 1 | How to pick a camera's video | **B:** the worker reports the video files in its `VIDEO_DIR`; the Cameras page offers them in a menu, and typing a path still works |
| 2 | Theme | **A:** light only |
| 3 | How long a login lasts | **A:** 12 hours, across tabs and browser restarts |
| 4 | Screen sizes | **A:** laptop first; usable on a phone, not polished |
| 5 | How to test | A real browser driven by Playwright, with a temporary admin and test cameras that were deleted afterwards. Your Desk A data was left alone |

Decision 1 needed two small additions outside the dashboard:
- The worker now sends its video list in `hello`, and again in a new `videos` message when the folder changes. It checks the folder every 30 s.
- The backend passes the list to browsers in `status`.

## The test

The test is `frontend/e2e/dashboard.spec.ts`. It has two parts.

**Part 1: the whole flow on a laptop screen** (1440 × 900).

1. Log in with a wrong password; the error is shown. Then log in with the right one.
2. On Cameras, add "E2E Desk B" and "E2E Desk C". Each video is picked from the menu the worker reported. Adding a third camera with a name already in use is refused.
3. On Live, Start Desk B. Check that the preview appears, a person is listed under "In view", and their timer ticks.
4. Switch to Desk C, then wait 20 s. The API shows Desk B's session ended as `switched`.
5. Stop. The page shows "Nothing is being tracked" and "Last run: E2E Desk C was stopped".
6. On People, check each person's active % and four times against `/api/people`.
7. On a person's page, check the number of timeline blocks and the totals against the API, the table view, and that the daily chart is drawn.
8. On Overview, check the overall % and the ranking against `/api/overview`.
9. Open both "Coming soon" pages, then log out.

Throughout part 1 it also records any uncaught error in the page, and any file the dashboard's own server didn't have. The test fails if either list isn't empty.

**Part 2: phone width** (390 px). It logs in and opens Live, People, Overview and Cameras from the phone's row of links. On each page it checks that nothing is wider than the screen.

**Result: both parts pass**, in about 70 s. A second run also passed. The test backend's log had no errors, and neither did the worker's log.

| Measure | Value |
|---|---|
| Frames processed per second on the laptop | 10.4–11.2 in the first 2 s, then 9.9–10.0 |
| Re-ID | The person in clip 3253209 was named Person 3 on the first run, and recognised again on the next (cosine 1.00) |
| Worker tests | 64 pass (1 new: the video list) |
| Backend tests | 34 pass (1 new) |
| Dashboard checks | TypeScript and ESLint are clean; the build makes 10 static pages |

The screenshots are in `outputs/step7/` and are not committed: they show Pexels clips.

## Problems found and fixed

| # | Problem | Fix |
|---|---|---|
| 1 | **A page could stay blank after clicking a link.** The build writes a small prefetch file for each page, and the browser fetches it by a flat name such as `live/__next.!KGFwcCk.live.__PAGE__.txt`. Next.js 16.5 on Windows writes nested folders instead, `live/__next.!KGFwcCk/live/__PAGE__.txt`, so every page link got a 404. After that, the Live page stayed blank once. | `frontend/scripts/flatten-export-segments.mjs` now runs after `next build` and moves each file to the name the browser asks for. On Linux, where Render builds, the files are already right and it changes nothing. The test now fails on any such 404. |
| 2 | People cards said "Settling…Not in view now" for someone out of view | Shows only "Not in view now" |
| 3 | The daily chart's axis read "0.8 min, 1.5 min, 2.3 min", wrapped onto two lines | Whole steps (1, 2, 5, 10, 15, 20, 30, 60), at most 5 of them, on a wider axis |
| 4 | "In view" cut "Not recognised yet" to "Not recognised y…" | The name wraps instead |
| 5 | The worker's labels on the preview were too small to read | Larger text and label box (`worker/vision/draw.py`) |
| 6 | Two cameras could have the same name. A test re-run added a second "E2E Desk B" | The Cameras form says "Another camera has this name" and won't save. The backend still accepts duplicates (see "Open questions") |
| 7 | On a phone the sidebar took 224 of 390 px, and tables squeezed into one letter per line | Below tablet width the sidebar becomes a scrollable row of links under the top bar. Wide tables scroll sideways inside their card. Live's columns may shrink |

Two problems were in the test itself, not the dashboard:
- Next.js adds its own hidden alert region, which the "wrong password" check first matched.
- On a re-run, the test checked for existing cameras before the table had loaded. That is how the duplicate in problem 6 was made. It now asks the API.

## Colours

The four state colours are the same in the dashboard and in the worker's preview boxes:

| State | Colour |
|---|---|
| Working | `#00b894` |
| On phone | `#f47230` |
| Idle | `#257de0` |
| Away | `#c2c2c2` |

The first choice was green, red, amber and grey. It failed a colour-blindness check: green and red looked almost the same (difference 4.0, where 8 is the target). These four pass in every pair. The state's name is always written next to its colour, and every chart has a table view with the same numbers.

## Cleanup after the test

- Deleted "E2E Desk B" (both copies) and "E2E Desk C", with their 6 sessions and 9 time segments.
- Deleted the one person seen only on them (Person 3), with their face fingerprints.
- Deleted the temporary admin and its password file.
- Stopped the test backend, worker and web server.

Your Desk A camera, Person 1 and Person 2, and their time are unchanged.

## Not tested

- **You using it:** your own click-through on the laptop, with `npm run dev` and your backend on 8765.
- **The dev server:** the test ran against the static build, not against `npm run dev`.
- **Other browsers:** Firefox and Safari were not tried, and neither was a real phone (only Chromium at phone width).
- **Controls the test never clicked:** the timeline's "Whole day" view, 30 days, earlier days, and Edit and Remove on Cameras.
- **Problem 1 on Linux:** only checked by reading Next's code; it will be seen at step 9.

## Open questions

1. Should the backend refuse a duplicate camera name too, not just the dashboard? That needs a database migration.
