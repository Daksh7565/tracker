# Step 7c results: dashboard redesign and Home page

Built and tested on the laptop 2026-12-05, in two stages:
- **Stage 1:** Home, login and the sidebar. You approved it from screenshots.
- **Stage 2:** every other page.

Test setup, as for step 7b:
- **Backend:** a separate copy on port 8766, using the Neon `dev` database.
- **Worker:** the laptop worker v0.8.0.
- **Dashboard:** the static build, served on port 3001.

**Summary:**
- **A new look for every page.** A light theme with a navy sidebar, one violet brand colour and the Inter font. The pages behave as before, and the state colours are unchanged.
- **A public Home page** at `/` explains the tracker to someone new: the flow from camera to dashboard, the four states, and what is and isn't kept.
- **Overview** now opens with five tiles, each with a 7-day trend line. A new API endpoint supplies the daily totals.
- **Pages show placeholders while loading.** Short notices confirm actions and report sessions that end by themselves.
- **Camera names must be unique**, in the database as well as the form.
- **The preview** is sent at 10 frames a second instead of 5.
- **All browser tests pass on the new pages**, including the OBS live camera test. All unit tests pass.
- **Still to come:** your review of the stage 2 screenshots, and your own click-through.

## What was decided before building

| # | Question | Decision |
|---|---|---|
| 1 | Look | **A:** light, navy sidebar, one violet brand colour; state colours unchanged |
| 2 | Home page | **A:** public, at `/`, before login |
| 3 | The flow | **A:** five animated steps |
| 4 | Home sections | **a, b, d:** the four states, privacy, a drawn picture of the Live page. No tech stack section |
| 5 | Name | **A:** keep "Office Activity Tracker", add a logo |
| 6 | Pages | **A:** restyle every page, keep how each one works |
| 7 | Extras | **a, b, c:** Overview tiles with 7-day trends, loading placeholders, notices. No Ctrl+K search |
| 8 | Order | **A:** stage 1 first, screenshots, your approval, then the rest |
| 9 | Speed | **A:** keep your `process_fps: 30`; raise the preview from 5 to 10 frames a second |
| 10 | Camera names | **A:** the backend refuses a name already in use |

## What changed

**Backend**
- **Unique camera names.** Migration `0003_unique_camera_names` adds a unique index on the lower-case name of active cameras. It is already applied to Neon `dev`.
  - If two active cameras already share a name, the migration stops and names them, so nothing is changed half-way.
  - The API answers 409, 'Another camera is already called "…". Pick another name.', when:
    - a camera is added or renamed onto a name in use;
    - a removed camera is brought back after its name was reused.
  - Names are trimmed and must be 1 to 100 characters.
  - A removed camera's name is free to use again.
- **Everyone's daily totals.** New: `GET /api/overview/daily?days=7` (1 to 90 days), in the same shape as a person's daily totals. Overview's trend lines use it.

**Worker**
- `preview_fps` is 10 (was 5) in `worker/config.yaml`. Your `process_fps: 30` is unchanged.

**Dashboard**
- **Look.**
  - Light theme with a navy sidebar, grouped into Monitor, Setup and Coming soon.
  - Violet `#5b45e0` for buttons, links, the logo and the active % trend.
  - The Inter font, bundled into the build, so nothing is fetched from Google when a page opens.
  - A new logo: a pulse line in a violet square.
- **Home (`/`)**, needing no login:
  - **Picture of the Live page.** Drawn, with made-up figures, and labelled as such.
  - **The five steps.** Camera, AI worker, activity rules, backend, dashboard. They play in turn, and can be paused or stepped through by clicking or with the buttons.
  - **The four states**, and the active % formula.
  - **Privacy:** no names, no video kept, faces kept as 128 numbers plus one small thumbnail, and consent first.
  - **The Log in button.** It reads "Open dashboard" when already logged in.
- **Login.** Two columns: a short description on the left, the form on the right.
- **Top bar.**
  - "Worker connected", with the worker's name, runtime and fps.
  - "Tracking <camera>" while a session runs.
  - The admin's email, and Log out.
- **Live.**
  - The camera name, LIVE tag, timer and fps sit in a bar above the picture instead of over it. Before, they covered the worker's box labels.
  - Each camera shows its kind as an icon.
- **People, Person, Cameras.** Restyled, with breadcrumbs on a person's page.
  - **Cameras form.** It warns "Another camera has this name." as you type, and disables Add camera.
  - **Cameras list on a phone.** Each camera stacks: name and status, then the source, then Edit and Remove.
- **Overview.**
  - **The tiles.** Five of them: active % for everyone, then working, on phone, idle and away. Each has a 7-day trend line. The trend is grey, and the chosen day is a dot in the tile's colour.
    - Hover or the arrow keys show each day's value, and screen readers hear all seven.
    - A day with nothing tracked counts as 0:00 for each state. For active %, it is a gap, not 0 %.
  - **The change.** The active % tile shows the change against the earlier days' average, e.g. "+4 pts vs the 6 earlier days' average".
  - **Ranking table.** Its separate rank number is gone. It sat next to numbered avatars and read as "2 2". The order and the Active column show the ranking.
- **Loading.** Grey placeholder shapes, which screen readers announce as "Loading…".
- **Notices** (bottom right). A notice appears for:
  - Start, Switch and Stop;
  - adding, saving or removing a camera;
  - a session that ends by itself (camera error, video ended, worker gone), on whatever page is open.

  Each notice only repeats what a page already shows.
- **The two items noted for the redesign in step 7b.**
  - The sidebar now says "Phase 1 pilot: test videos and test cameras."
  - The Live preview's labels are no longer covered.

## The tests

**Unit tests.**
- Backend: 40 pass. 4 are new: 3 cover unique camera names, and 1 covers everyone's daily totals. The migration test also checks the new index.
- Worker: 71 pass.
- Dashboard: the TypeScript check and the linter are clean.

**Browser tests** (Playwright driving Chromium, against the static build). The step 7 and 7b tests were updated for the new pages:
- **The full flow now starts on Home.** It checks the headline and the first step of the flow, then logs in from there.
- **Cameras.** After adding the two cameras, it types the first one's name in lower case. It checks the warning appears and Add camera is disabled.
- **At phone width,** it checks Home and Login fit the screen, as well as the pages after login.

| Test | Result |
|---|---|
| Full flow: Home, log in, add cameras, start, switch, stop, People, a person, Overview, Coming soon, log out | passed, 1.0 min |
| Phone width: every page fits the screen | passed, 11 s |
| Live camera with OBS Virtual Camera: add, start, preview, close OBS, error shown | passed, 40 s |

The two tests that watch for page errors (the full flow and the live camera test) saw none.

Screenshots are in `outputs/redesign/`. They are not in git, because they show the Pexels clips.

## Problems found and fixed

**In the dashboard**
1. **The Home page didn't build.** The logo used a helper from a module that runs only in the browser, and Home is built on the server. The logo now has its own copy.
2. **The logo was invisible at phone width.** It was drawn twice with the same internal colour-gradient name, and the first copy sat in the hidden sidebar. It now uses a plain CSS gradient.
3. **Home: the picture's caption was covered** by the floating "Person 1 · today" card. Moved to the right.
4. **Home: the three facts under the buttons wrapped awkwardly.** They now wrap as a list.
5. **Notices never closed.** Their timer restarted every time the page redrew.
6. **Overview: the trend lines showed only a dot** when most of the 7 days had no data. Now:
   - states count 0:00 on empty days;
   - a faint zero line shows the whole week;
   - a day with no neighbour to join gets its own small dot.
7. **Overview: the active % tile's note** was squeezed into a narrow column beside the trend. It now runs under the value, full width.
8. **Overview: the rank numbers** next to numbered avatars read as "2 2". The rank column was dropped.
9. **Phone, Overview: the trend lines were missing.** They load after the day's figures, and the tiles showed nothing meanwhile. They now show placeholders.
10. **Phone, Cameras: the table was squeezed.** File names broke mid-word, and Edit and Remove were off-screen. Each camera now stacks.

**In the tests**
- **"Coming soon" matched twice.** The sidebar's group label has the same words, so the check now looks in the page body only.
- **A screenshot was taken mid-fade.** The test clicked through three links within the sidebar's 150 ms colour fade. Screenshots now finish fades first. The test also waits for each page's own heading.

## Not tested

- **Your review of the stage 2 pages.** Stage 1 was approved; the rest is for you to look at.
- **`npm run dev`.** The tests ran against the static build only.
- **Other browsers.** Only Chromium was tested; Firefox and Safari were not.
- **Assistive technology.**
  - No screen reader was used. Labels and roles are in place, and the tests find elements by them.
  - The reduced-motion setting, which stops the Home animation, was not tried.
  - Using the trend lines by hover or keyboard was not tried by a person.
- **The preview at 10 frames a second** was not measured. Unmeasured: the rate a browser actually gets, and the extra bandwidth when the worker runs on Colab.
- **From step 7b, still open:**
  - a real webcam or Iriun;
  - the worker on Colab at `process_fps: 30`.
- **Undoing migration 0003 on Neon** was not run. The migration test undoes every migration on SQLite only.

## Cleanup

Everything the tests made was removed afterwards:
- the cameras "E2E Desk B", "E2E Desk C" and "E2E Live", with their time and the test person seen only on them;
- the temporary admin and its password file.

The database is back to Desk A, Person 1 and Person 2, with one login. OBS's settings were restored from the backup and checked byte for byte. Its test profile and scene were deleted. The dashboard was rebuilt with its normal settings.

## Added after your review: the camera menu

You asked for live cameras and their names to be filled in automatically. With no worker connected, the form showed only a box to type a camera's name in.

**Decided** ("1 yes, 2A, 3A"):

| # | Question | Decision |
|---|---|---|
| 1 | The worker connects while the form is open | **Yes:** the menu appears and its first camera (or video) is picked by itself. Before, it stayed on "Another name (type it)…" until the form was reopened |
| 2 | Name | **A:** a new live camera takes the camera's own name, e.g. "OBS Virtual Camera", until a name is typed |
| 3 | No worker connected | **A:** the backend remembers the last camera list and the form offers it, saying which worker reported it and when |

**What changed**
- **Backend.** The hub keeps the latest non-empty camera list a worker reported, with the worker's name and the time.
  - **When it is sent.** Only while no worker is connected, as `last_devices` in `status`. While a worker is connected, its own list is used.
  - **What doesn't replace it.** A worker with no camera, such as Colab.
  - **Where it is kept.** In memory only, so a backend restart forgets it until a worker connects again. No database change.
- **Dashboard, Cameras form.**
  - **The menus follow the worker** while the form is open. A camera picked from the list and then gone from it stays as typed text, so what was picked is still what gets saved.
  - **Name.** For a new live camera, it follows the chosen camera, with the note "The camera's own name. Change it if you like." Once you type a name, it stays. When editing a camera, its name is never changed.
  - **With no worker:** "No worker is connected. These are the cameras laptop last reported, on Sat, Dec 5 at 15:39; start it before starting the camera."
- **Dashboard, live link.** It now keeps `last_devices` from each status message. Before, it copied only the worker and the session. The new browser test found this.

**Tests**
- **Backend: 41 pass.** The new test checks three things:
  - the list is kept after the worker leaves;
  - it isn't sent while a worker is connected;
  - a worker without cameras doesn't replace it.

  The existing status test now also expects `last_devices`.
- **New browser test `camera-list.spec.ts`: passed.** It ran against a freshly started test backend. It starts the laptop worker itself, then stops it. In order, it checks:
  1. with no worker and no list, the form shows the typing box and says where cameras come from;
  2. with the form still open, the worker connects; the first camera is picked and the Name fills in with it;
  3. a typed name stays when the source is switched away and back;
  4. once the worker is stopped, a new form offers the same cameras, says which worker reported them and when, and fills in the Name.

  The laptop listed Iriun Webcam, Integrated Webcam and OBS Virtual Camera. Listing them didn't switch any on.
- **Step 7 browser tests:** the full flow and the phone width test passed again.
- **The OBS live camera test was not re-run.** Its form steps type the name first, which the new test covers ("a typed name stays").

**Problems found and fixed**
- **The live link dropped the remembered list.** See above.
- **The new test couldn't start the worker through `cmd.exe`.** It refuses a path like `.venv\Scripts\python.exe`. The test now starts the program directly.

**Cleanup:**
- **Removed:** the test cameras, the test person seen only on them, the temporary admin and its password file. The database is back to Desk A, Person 1 and Person 2.
- **Stopped:** no test worker or server is left running.
