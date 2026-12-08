# Open tasks

Raised 2026-12-07, after phone cameras (plan step 7d) went live on Render. Each task records what was seen, what the code shows, what's decided, and what's left. Suggested order: **2 and 3 together**, then 1, then 4.

| # | Task | Status |
|---|---|---|
| 1 | Where the worker runs (free, or on free credits) | To discuss |
| 2 | Speed: phone cameras run at 4–5 fps | Agreed, to build |
| 3 | Wrong people: two boxes on one person, a chair counted as a person | Two boxes: fixed 2026-12-08 (worker 0.9.2). Chair: needs a clip |
| 4 | Dashboard: livelier and more interactive | Live + Overview built 2026-12-08, waiting for approval |
| 5 | Through Render, the backend's "why I'm closing" codes never arrive | Found 2026-12-07, to discuss |
| 6 | A camera sent from a computer stops when its tab is in the background | Found 2026-12-07, to discuss |

---

## 1. Where the worker runs

**Now:** the worker (the models) runs on the laptop, or on Colab started by hand. Render only hosts the backend and the dashboard: it has no GPU, and its free plan has 512 MB of memory.

**Known so far:**
- A card can be arranged for a service that needs one for its free credits.
- If the tracker works well, a proper server will be bought later. So this is about the testing period.

**Options found on 2026-12-07.** Free offers change often, and several figures come from third-party sites, so check each provider's own page before choosing.

| Option | Free part | Catch |
|---|---|---|
| Colab (now) | T4 GPU, sessions up to 12 h | Nothing guaranteed. Disconnects when idle (about 90 min, unofficial). A browser tab must stay open |
| Kaggle notebooks | About 30 GPU hours a week, 12 h sessions | Internet access needs a phone check. Started by hand, like Colab |
| Modal | $30 credit a month, about 50 T4 hours | The backend could start the worker when Start is pressed, and stop it afterwards. May need a card |
| Lightning AI | Reportedly cut to 50 GPU hours (Nov 2026) | Unclear whether monthly or one-time |
| CPU-only servers (Oracle, Hugging Face) | Oracle reportedly halved; Hugging Face reportedly needs a paid plan now | No GPU: too slow |
| The phone runs the models itself | No worker needed for phone cameras | See below |

**The phone running the models:** when a phone camera starts, the browser downloads the models once and keeps them. That is about 120 MB with the `s` models and faces, or about 60 MB with `n`. They are loaded into the phone's memory and run on its GPU. Only the results (states, boxes, times) go to Render: no pictures.
- **For:** no worker, no GPU bill. Render's 5 GB a month stops mattering.
- **Against:**
  - the tracker, activity rules and face check must be written again in JavaScript, and kept in step with the Python version;
  - the phone heats up and uses battery;
  - speed depends on the phone;
  - office CCTV cameras still need a worker.

**A related limit:** Render's free plan sends out 5 GB a month. A phone camera uses about 1.9 GB per hour of tracking, plus about 0.5 GB an hour while a Live page shows it. That is about **2 hours of phone camera a month**.

**Next:** discuss the options, then decide.

---

## 2. Speed: phone cameras run at 4–5 fps

**Seen:** the laptop worker processes 9–11 pictures a second, a GPU 20–21. With a phone camera it drops to 4–5. That was with the worker on the laptop, and the laptop and phone on Wi-Fi.

**Cause, found in the code and measured:**
- The worker asks Render for one phone picture, and asks for the next only when that one arrives ([worker/service/source.py](worker/service/source.py), `BrowserSource.read`).
- Render's server is in Ohio. The round trip from the laptop was measured at **0.25–0.35 s**, which caps it at about 3–4 pictures a second, whatever the GPU.
- The same code ran at 10 a second in the laptop test, with no internet in between.

**Decided:** aim for a steady **10 pictures a second**. More adds little for the activity rules, and costs data and compute.

**Plan:**
- [ ] **Keep 3 pictures on the way.** The worker asks for up to 3 at once, and the backend sends each new phone picture while a request is waiting. Pictures arrive about 10 a second; each is still about 0.3 s old.
- [ ] **Measure where the time goes:**
  - [x] a per-picture breakdown in the worker's log, every 30 s: body model, object model, face check, tracking, preview, and the wait for the next picture. For phone cameras it also gives the pictures received, those replaced unused, and how long each took to arrive (worker 0.9.1, 2026-12-07);
  - [x] the Colab notebook defaults to Render, wakes it, and measures Colab's round trip to it. From the laptop, the same check gave 263 ms;
  - [x] **Colab** (T4, `m` models, the laptop's camera through the dashboard on Render), 2026-12-07:
    - **Speed:** 8.6 and 9.1 pictures a second.
    - **Per picture:** body model 33 ms, object model 33 ms (on every 2nd picture), faces 0–1, tracking 2, preview 6. So the GPU could do about 18 a second.
    - **The rest is waiting:** 56–62 ms for each picture, which arrives 104 ms after the worker asks (median); none are replaced unused.
    - **So Colab is near the 10-a-second goal already.** The one-at-a-time asking costs about 1 picture a second there, and much more on the laptop worker (263 ms round trip).
  - [ ] the same lines from the laptop worker, and Colab's round trip from the notebook's wake cell;
  - [ ] on the phone, how many pictures a second it sends.
- [ ] **Speed up the models only if the breakdown says so.** For example, a smaller, faster model format for Intel chips (INT8), or running the object model on every 3rd picture.

**Why not a thread pool on Render:** Render isn't busy; it's waiting. The backend already sends many things at once without threads, and it has a tenth of a CPU. The slow part is the rule "ask for the next picture only when this one arrives". The fix changes that rule, so that 3 pictures travel at the same time.

**Later, open:**
- smaller phone pictures (640 px instead of 960) to halve the data, at some cost to face checks;
- moving Render and Neon to Singapore, which cuts the lag from the laptop but adds lag for Colab, which usually runs in the US.

---

## 3. Wrong people: two boxes on one person, a chair counted as a person

**Seen:**
- Two boxes on the same person, with both the laptop camera and the phone camera.
- A chair's headrest tracked as a person, and counted as **working**.

**Causes, found in the code** (before measuring; see "Measured" below for what turned out to matter):
- **The tracker loses people who move.** It links a new box to a person only if it overlaps where it expected them by at least 20%. Its guess moves forward once per picture, not per second ([worker/vision/tracking/kalman.py](worker/vision/tracking/kalman.py)).
  - When the link fails, the old box turns grey ("lost") and waits 5 s, and the new box gets a new ID.
  - The face check compares a new ID only with people who are already away ([worker/vision/faces/identity.py](worker/vision/faces/identity.py)). So the new ID can become a **second Person N**, and that time is counted twice.
  - Fewer pictures a second (task 2) makes this worse.
- **The model sometimes gives two boxes for one person**, for example the whole body and the upper body. The duplicate check removes only boxes that overlap by more than 70% (`nms_iou: 0.7` in [worker/config.yaml](worker/config.yaml)).
- **The person check is easy to pass.** A new box counts as a person if the model is at least 50% sure of it over 4 s, or if it moves ([worker/vision/activity/filters.py](worker/vision/activity/filters.py)). A headrest the model mistakes for a head passes. It then counts as working because it's near a laptop or monitor ([worker/vision/activity/rules.py](worker/vision/activity/rules.py)).

**Plan:**
- [x] **Test first, so each fix is measured** ([scripts/measure_duplicates.py](scripts/measure_duplicates.py)): the sample clips at 10 and 5 pictures a second and at uneven phone-like gaps, `s` and `m` models (2026-12-08).
  - [ ] still needed: a clip of an empty chair at a desk (about 30 s, laptop camera) for the headrest case.
- [x] **Tracker** (2026-12-08, worker 0.9.2; [docs/results/task3-double-boxes.md](docs/results/task3-double-boxes.md)):
  - [x] two boxes whose **body points** coincide are one person: the less confident box is dropped. Not "a box mostly inside another": your Live screenshot showed a real person (ID 2) entirely inside your own box;
  - [x] a new box whose body points sit where a just-lost person's were (under 1 s ago) takes their ID back. Not "any box nearby": in a busy clip that gave people the wrong IDs;
  - [ ] ~~its guess moves per second, not per picture~~: not needed. The measurement found only 3–5 such cases over all clips.
- [ ] **Person check:** a person needs real body evidence (head and shoulder points), not just a confident box. Something that never moves at all for several minutes becomes a ghost. Waits for the headrest clip.
- [x] **Preview:** grey "lost" boxes are no longer drawn. The person stays in "In view", as "out of sight".

**Measured, 2026-12-08** (10 clips, `s` model, 10 pictures a second):
- pictures with two boxes on one person: **80 → 0**; IDs **43 → 40** (45 → 40 at uneven gaps);
- the full worker on the clip with a double box: **4 people named → 3** (one man had been counted twice);
- every box dropped and every ID handed back was checked by eye in a picture: all the same person.
- **Left:** one person's box can still grow and shrink (whole body ↔ upper body), with the same ID. Only video files were tested, no live or phone camera.

**Seen again on 2026-12-07** (the laptop's camera, worker on Colab):
- **A double box:** the man in the white shirt had two boxes, one around the whole body and one around the upper body. "In view" listed 4 people for 3 in the room: tracks 4 and 5 were both him. This is the model's double box, the second cause above.
- **A phone call counted as working:** someone holding a phone to his ear was labelled "working". The phone, mostly hidden by the hand, wasn't detected.

**Needed:** a screenshot or short clip of the headrest case.

---

## 4. Dashboard: livelier and more interactive

**Seen:** the pages look pale: white cards on light grey, one violet accent, almost no motion. The dashboard has no animation library.

**Decided:**
- Stay light, with stronger colour, motion, and a dark area around the live preview on the Live page.
- No reference site. It should be **more interactive**, not just animated.

**Ideas, to turn into a proposal:**
- **Colour:**
  - rows and chips tinted by state (green working, orange phone, blue idle);
  - gradient KPI tiles on Overview;
  - a dark, "control room" frame around the live preview.
- **Motion:**
  - timers and KPIs that count up;
  - people sliding into "In view" and fading out when they leave;
  - a pulse when someone's state changes;
  - a glow on the preview while tracking;
  - charts that draw in;
  - page fades.
- **Interaction:**
  - **Live page:** click a person in the list to highlight their box in the preview, and the other way round;
  - **Live page:** a running feed of state changes ("Person 2 is on the phone · 11:42");
  - **Charts:** hover for exact times; pick a range (today / 7 days / 30 days); click a day to see it.
  - **People page:** sort and filter by state, with a small trend line per person.
- **Accessibility:** motion switches off for anyone who turned off animations on their device. Colour is never the only sign: the state's name is always shown.

**Plan:**
- [x] A proposal for Live and Overview, with screenshots, for approval (as with the redesign). Built 2026-12-08, **waiting for approval**. Screenshots in `outputs/design/` (`*-before.png` and `*-after3.png`).
- [ ] Then the other pages.

**In the proposal (2026-12-08):**
- **Live:**
  - a dark control-room panel around the preview: LIVE badge, timer, fps, a glow while tracking, a state meter under the picture;
  - "In view": a filter by state, a colour bar per person, a flash when their state changes;
  - an "Activity" feed of changes, built in the browser from the live updates (it starts empty when the page opens). Clicking a person shows only their changes.
- **Overview:** a gradient hero tile with the active share and a ring; state tiles that sort the table when pressed; sortable column headers; a 7 / 14 / 30-day range; numbers count up, bars grow in, and trend lines draw in.
- **Not done:** highlighting a person's box in the preview. The preview is a finished picture from the worker, so this needs the worker to send the box positions.

---

## 5. Through Render, the backend's "why I'm closing" codes never arrive

**Seen:** after a camera session ended by itself, the dashboard opened the camera link 5 more times (Render's log, 2026-12-07).

**Cause, tested:**
- The backend says why it closes a link with a code: 4001 (the session ended), 4000 (another device or worker took over), 4409 (camera not running), 4401 (not logged in).
- **Locally**, a link with a bad login is refused at once with 4401.
- **Through Render**, the same test gets no code. The link just drops 20–30 s later, which looks like a network break, so the dashboard tries again.
- The likely cause is Render's proxy dropping the close message. It isn't the package versions: they're the same as on the laptop.

**Risks:**
- A dashboard keeps reconnecting after its session ended, as seen.
- A replaced worker (laptop vs Colab) may not learn that it was replaced. It could then reconnect and push the other one out, back and forth. Not seen yet; untested.

**Proposed fix:** the backend sends the reason as an ordinary message just before closing, on all three links (camera, live, worker). The dashboard and the worker act on that message. The close code stays as a backup.

---

## 6. A camera sent from a computer stops when its tab is in the background

**Seen:** the laptop's camera session ended with "stopped sending pictures (keep its page open, with the screen on)" (2026-12-07, about 15:30), most likely while the Colab tab was in front.

**Cause:** by design, the dashboard sends pictures only while its page is on screen ([frontend/src/lib/cameraFeed.tsx](frontend/src/lib/cameraFeed.tsx), `capture`). A phone can't send from the background anyway. After 10 s without pictures, the worker ends the session.

**Options:**
- Keep the dashboard on screen: Colab in a separate window, side by side.
- Let a computer keep sending from a background tab. This needs testing first, because Chrome slows background tabs down.
