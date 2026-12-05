/**
 * Plan step 7, end to end: log in, add two cameras from the worker's video list, Start one, see the
 * preview and the timers, switch to the other, Stop, then check that People, a person's page and the
 * Overview show the same numbers as the API.
 *
 * Needs, already running: the backend, a worker connected to it (its VIDEO_DIR must hold the two test
 * clips below), and the dashboard (npm run dev, or the static build served on port 3000).
 *
 *   $env:E2E_EMAIL = "<admin email>"; $env:E2E_PASSWORD = Read-Host -MaskInput "Password"
 *   $env:E2E_API_URL = "http://127.0.0.1:8765"     # the backend (default)
 *   $env:E2E_SHOTS = "..\outputs\step7"           # optional: save a screenshot of each page here
 *   npx playwright test
 *
 * It leaves the two "E2E" cameras and their recorded time in the database. To remove them, and anyone seen only on them:
 *   cd ..\backend; .venv\Scripts\python -m app.cli purge-camera --name "E2E Desk B" --yes   (and "E2E Desk C")
 */

import { type Locator, type Page, expect, test } from "@playwright/test";

const EMAIL = process.env.E2E_EMAIL ?? "";
const PASSWORD = process.env.E2E_PASSWORD ?? "";
const API = (process.env.E2E_API_URL ?? "http://127.0.0.1:8765").replace(/\/+$/, "");
const SHOTS = process.env.E2E_SHOTS;
const CAM_B = { name: "E2E Desk B", video: "pexels-3253209-hd_1920_1080_25fps.mp4" };
const CAM_C = { name: "E2E Desk C", video: "pexels-9883925-hd_1920_1080_30fps.mp4" };
const STATES = ["working", "phone", "idle", "away"] as const;

type Totals = Record<(typeof STATES)[number], number> & { active_pct: number | null };

test.skip(!EMAIL || !PASSWORD, "Set E2E_EMAIL and E2E_PASSWORD");

function fmtDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}

const fmtPct = (p: number | null) => (p === null ? "–" : `${Math.round(p)}%`);

async function shot(page: Page, name: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true, animations: "disabled" }); // no half-done fades
}

async function apiGet<T>(page: Page, path: string): Promise<T> {
  const token = await page.evaluate(() => JSON.parse(localStorage.getItem("tracker.auth") ?? "{}").token as string);
  const r = await page.request.get(API + path, { headers: { Authorization: `Bearer ${token}` } });
  expect(r.ok(), `${path}: ${r.status()}`).toBeTruthy();
  return (await r.json()) as T;
}

function card(page: Page, heading: string): Locator {
  return page.locator("section", { has: page.getByRole("heading", { name: heading, exact: true }) });
}

async function addCamera(page: Page, cam: { name: string; video: string }) {
  const cameras = await apiGet<{ name: string }[]>(page, "/api/cameras");
  if (cameras.some((c) => c.name === cam.name)) return; // a re-run
  await page.getByRole("button", { name: "Add camera" }).click();
  const name = page.getByLabel("Name", { exact: true });
  await name.fill(cam.name);
  const video = page.getByLabel("Video", { exact: true });
  await expect(video.locator("option", { hasText: cam.video })).toHaveCount(1); // offered by the worker
  await video.selectOption(cam.video);
  await page.getByRole("button", { name: "Add camera" }).last().click();
  await expect(name).toBeHidden(); // the form closes once the backend has it
  await expect(page.getByRole("cell", { name: cam.name, exact: true })).toHaveCount(1);
}

async function expectRunning(page: Page, name: string) {
  await expect(page.getByRole("banner")).toContainText(`Tracking ${name}`, { timeout: 60_000 });
  await expect(page.getByRole("img", { name: `Live view of ${name}` })).toBeVisible({ timeout: 60_000 });
}

test("dashboard end to end", async ({ page, baseURL }) => {
  const tz = await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone);
  const problems: string[] = []; // uncaught page errors, and files the dashboard's own server didn't have
  page.on("pageerror", (e) => problems.push(`error: ${e.message}`));
  page.on("response", (r) => {
    if (r.status() >= 400 && baseURL && r.url().startsWith(baseURL)) problems.push(`${r.status()} ${r.url()}`);
  });

  await test.step("Home, then log in", async () => {
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("working day");
    await expect(page.getByRole("button", { name: "Step 1 Camera" })).toBeVisible(); // the flow
    await shot(page, "home");
    await page.getByRole("link", { name: "Log in" }).first().click();
    await expect(page).toHaveURL(/\/login\/$/);
    await page.getByLabel("Email").fill(EMAIL);
    await page.getByLabel("Password").fill("not-the-password-123");
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "Wrong email or password" })).toBeVisible();
    await page.getByLabel("Password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/live\/$/);
    await expect(page.getByRole("banner")).toContainText("Worker connected");
  });

  await test.step("add two cameras from the worker's video list", async () => {
    await page.getByRole("link", { name: "Cameras" }).first().click();
    await expect(page).toHaveURL(/\/cameras\/$/);
    await addCamera(page, CAM_B);
    await addCamera(page, CAM_C);
    await page.getByRole("button", { name: "Add camera" }).click(); // a name already in use is refused
    await page.getByLabel("Name", { exact: true }).fill(CAM_B.name.toLowerCase());
    await expect(page.getByText("Another camera has this name.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Add camera" }).last()).toBeDisabled();
    await shot(page, "cameras");
    await page.getByRole("button", { name: "Cancel" }).click();
  });

  await test.step("start: preview and timers", async () => {
    await page.getByRole("link", { name: "Live" }).click();
    await expect(page.getByRole("heading", { name: "Live", exact: true })).toBeVisible();
    const row = page.getByRole("listitem").filter({ hasText: CAM_B.name });
    await row.getByRole("button", { name: "Start" }).click();
    await expectRunning(page, CAM_B.name);
    const people = card(page, "In view").getByRole("listitem");
    await expect(people.first()).toBeVisible({ timeout: 60_000 });
    const before = await people.first().innerText();
    await expect.poll(() => people.first().innerText(), { timeout: 10_000 }).not.toBe(before); // the timer ticks
    await shot(page, "live-desk-b");
  });

  await test.step("switch cameras", async () => {
    const row = page.getByRole("listitem").filter({ hasText: CAM_C.name });
    await row.getByRole("button", { name: "Switch" }).click();
    await expectRunning(page, CAM_C.name);
    await page.waitForTimeout(20_000); // let some time build up
    await shot(page, "live-desk-c");
    const sessions = await apiGet<{ camera_name: string; end_reason: string | null }[]>(page, "/api/sessions?limit=2");
    expect(sessions[1]).toMatchObject({ camera_name: CAM_B.name, end_reason: "switched" });
  });

  await test.step("stop", async () => {
    await page.getByRole("listitem").filter({ hasText: CAM_C.name }).getByRole("button", { name: "Stop" }).click();
    await expect(page.getByText("Nothing is being tracked")).toBeVisible();
    await expect(page.getByText(`${CAM_C.name} was stopped`)).toBeVisible();
    await shot(page, "live-stopped");
  });

  let firstPersonId: string | null = null;
  await test.step("People shows the API's numbers", async () => {
    await page.getByRole("link", { name: "People" }).click();
    const data = await apiGet<{ people: { id: string; label: string; totals: Totals }[]; unidentified: Totals }>(
      page,
      `/api/people?tz=${encodeURIComponent(tz)}`,
    );
    const tracked = data.people.filter((p) => STATES.some((s) => p.totals[s] > 0));
    expect(tracked.length + (STATES.some((s) => data.unidentified[s] > 0) ? 1 : 0)).toBeGreaterThan(0);
    for (const p of tracked) {
      const c = page.getByRole("link").filter({ has: page.getByText(p.label, { exact: true }) }).first();
      await expect(c).toContainText(fmtPct(p.totals.active_pct));
      for (const s of STATES) await expect(c).toContainText(fmtDuration(p.totals[s]));
    }
    firstPersonId = tracked[0]?.id ?? null;
    await shot(page, "people");
  });

  await test.step("a person's page", async () => {
    test.skip(!firstPersonId, "nobody was recognised");
    await page.goto(`/person/?id=${firstPersonId}`);
    const tl = await apiGet<{ segments: { start: string; end: string }[]; totals: Totals }>(
      page,
      `/api/people/${firstPersonId}/timeline?tz=${encodeURIComponent(tz)}`,
    );
    const drawn = tl.segments.filter((s) => Date.parse(s.end) > Date.parse(s.start)).length; // zero-length: no block
    await expect(page.getByRole("list", { name: "Timeline" }).getByRole("listitem")).toHaveCount(drawn);
    for (const s of STATES) await expect(page.getByText(fmtDuration(tl.totals[s])).first()).toBeVisible();
    await card(page, "The day").getByRole("button", { name: "Show as table" }).click();
    await expect(card(page, "The day").locator("tbody tr")).toHaveCount(tl.segments.length);
    await expect(page.locator(".recharts-surface").first()).toBeVisible();
    await shot(page, "person");
  });

  await test.step("Overview shows the API's numbers", async () => {
    await page.getByRole("link", { name: "Overview" }).click();
    const ov = await apiGet<{ totals: Totals; people: { label: string; totals: Totals }[] }>(
      page,
      `/api/overview?tz=${encodeURIComponent(tz)}`,
    );
    await expect(page.getByText(fmtPct(ov.totals.active_pct), { exact: true }).first()).toBeVisible();
    const rows = page.locator("tbody tr");
    for (const [i, p] of ov.people.entries()) {
      await expect(rows.nth(i)).toContainText(p.label);
      await expect(rows.nth(i)).toContainText(fmtPct(p.totals.active_pct));
    }
    await shot(page, "overview");
  });

  await test.step("coming soon pages, and log out", async () => {
    for (const name of ["Alerts", "AI summaries"]) {
      await page.getByRole("link", { name }).click();
      await expect(page.getByRole("heading", { name, exact: true })).toBeVisible(); // this page, not the one before
      await expect(page.getByRole("main").getByText("Coming soon")).toBeVisible(); // not the sidebar's group label
    }
    await shot(page, "summaries");
    await page.getByRole("button", { name: "Log out" }).click();
    await expect(page).toHaveURL(/\/login\/$/);
  });

  expect(problems).toEqual([]);
});

test("phone width: every page fits the screen", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(await overflow(), "home is wider than the screen").toBeLessThanOrEqual(0);
  await shot(page, "phone-home");
  await page.goto("/login/");
  expect(await overflow(), "login is wider than the screen").toBeLessThanOrEqual(0);
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page).toHaveURL(/\/live\/$/);
  for (const [path, title] of [["live", "Live"], ["people", "People"], ["overview", "Overview"], ["cameras", "Cameras"]]) {
    await page.getByRole("link", { name: title, exact: true }).click(); // the phone's row of links
    await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible();
    await expect(page.getByText("Loading…")).toHaveCount(0);
    expect(await overflow(), `${path} is wider than the screen`).toBeLessThanOrEqual(0);
    await shot(page, `phone-${path}`);
  }
});
