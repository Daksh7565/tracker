/**
 * Plan step 7d: a phone camera (source type "browser"). At phone size, add "E2E Phone", press Start: the
 * dashboard asks for this device's camera and sends it to the worker through the backend. Then check:
 * - the LIVE preview with the worker's boxes, and the "sending" strip;
 * - tracking goes on on another page, while the preview pictures stop coming (they cost the server data);
 * - switching to the front camera, and Stop;
 * - the page going away ends the session after about 10 s with "stopped sending pictures".
 *
 * Chromium's fake camera plays a clip, so no real camera is switched on. Make the clip once, from the repo
 * root, into outputs\ (never committed): worker\.venv\Scripts\python scripts\fake_camera.py. Then:
 *
 *   $env:E2E_FAKE_CAMERA = (Resolve-Path ..\outputs\phone-camera\fake-camera.mjpeg).Path
 *   $env:E2E_WORKER_ID = "colab-standin"                 # optional: the worker expected to run it
 *   npx playwright test phone-camera                     # plus E2E_EMAIL, E2E_PASSWORD, E2E_API_URL
 *
 * It leaves the "E2E Phone" camera; to remove it:
 *   cd ..\backend; .venv\Scripts\python -m app.cli purge-camera --name "E2E Phone" --yes
 */

import { type Page, expect, test } from "@playwright/test";

const EMAIL = process.env.E2E_EMAIL ?? "";
const PASSWORD = process.env.E2E_PASSWORD ?? "";
const API = (process.env.E2E_API_URL ?? "http://127.0.0.1:8765").replace(/\/+$/, "");
const SHOTS = process.env.E2E_SHOTS;
const FAKE = process.env.E2E_FAKE_CAMERA ?? "";
const WORKER = process.env.E2E_WORKER_ID;
const NAME = "E2E Phone";

test.skip(!EMAIL || !PASSWORD || !FAKE, "Set E2E_EMAIL, E2E_PASSWORD and E2E_FAKE_CAMERA");

test.use({
  viewport: { width: 390, height: 844 },
  deviceScaleFactor: 2,
  isMobile: true,
  hasTouch: true,
  permissions: ["camera"],
  launchOptions: {
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-video-capture=${FAKE}`],
  },
});

async function shot(page: Page, name: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true, animations: "disabled" });
}

type Status = {
  worker: { connected: boolean; worker_id: string | null; devices: string[]; fps: number | null };
  session: { camera_name: string; status: string } | null;
};
type Session = { camera_name: string; ended_at: string | null; end_reason: string | null; error: string | null; worker_id: string | null };

/** Preview pictures this page has received on the live link so far. */
const framesIn = (page: Page) => page.evaluate(() => (window as unknown as { __frames: number }).__frames);

test("a phone camera: start, preview, other pages, stop, and the page going away", async ({ page, baseURL }) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(`error: ${e.message}`));
  page.on("response", (r) => {
    if (r.status() >= 400 && baseURL && r.url().startsWith(baseURL)) problems.push(`${r.status()} ${r.url()}`);
  });
  // Count the binary messages (preview pictures) on the live link.
  await page.addInitScript(() => {
    const w = window as unknown as { __frames: number; WebSocket: typeof WebSocket };
    w.__frames = 0;
    const Base = w.WebSocket;
    w.WebSocket = class extends Base {
      constructor(url: string | URL, protocols?: string | string[]) {
        super(url, protocols);
        if (String(url).endsWith("/ws/live"))
          this.addEventListener("message", (e) => {
            if (typeof e.data !== "string") w.__frames++;
          });
      }
    };
  });

  let token = "";
  const apiGet = async <T,>(path: string): Promise<T> => {
    const r = await page.context().request.get(API + path, { headers: { Authorization: `Bearer ${token}` } });
    expect(r.ok(), `${path}: ${r.status()}`).toBeTruthy();
    return (await r.json()) as T;
  };
  const row = () => page.getByRole("listitem").filter({ hasText: NAME });
  const strip = () => page.getByRole("status").filter({ hasText: "This device is sending" });

  await test.step("log in", async () => {
    await page.goto("/login/");
    await page.getByLabel("Email").fill(EMAIL);
    await page.getByLabel("Password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/live\/$/);
    await expect(page.getByRole("banner")).toContainText("Worker connected");
    token = await page.evaluate(() => JSON.parse(localStorage.getItem("tracker.auth") ?? "{}").token as string);
    const st = await apiGet<Status>("/api/status");
    if (WORKER) expect(st.worker.worker_id).toBe(WORKER);
    console.log(`worker ${st.worker.worker_id}, its cameras: ${JSON.stringify(st.worker.devices)}`);
  });

  await test.step("add a phone camera", async () => {
    await page.getByRole("link", { name: "Cameras" }).first().click();
    await expect(page).toHaveURL(/\/cameras\/$/);
    const cameras = await apiGet<{ name: string }[]>("/api/cameras");
    if (!cameras.some((c) => c.name === NAME)) {
      await page.getByRole("button", { name: "Add camera" }).click();
      await page.getByLabel("Name", { exact: true }).fill(NAME);
      await page.locator("label", { hasText: "Phone camera" }).click();
      await expect(page.getByRole("radio", { name: "Back camera" })).toBeChecked();
      await expect(page.getByText("The pictures come from the phone (or computer) that presses Start")).toBeVisible();
      await shot(page, "phone-camera-form");
      await page.getByRole("button", { name: "Add camera" }).click();
    }
    await expect(page.getByRole("row").filter({ hasText: NAME })).toContainText("Back camera");
    await shot(page, "phone-camera-list");
  });

  await test.step("start it: this device's camera goes to the worker", async () => {
    await page.getByRole("link", { name: "Live" }).first().click();
    await expect(row()).toContainText("Phone camera · back camera");
    await row().getByRole("button", { name: /Start|Switch/ }).click();
    await expect(strip()).toContainText("sending its back camera");
    await expect(page.getByText("Tracking", { exact: true })).toBeVisible({ timeout: 60_000 });
    await expect(page.getByRole("img", { name: `Live view of ${NAME}` })).toBeVisible({ timeout: 60_000 });
    await expect(page.getByText(/[1-9]\d* (person|people)/).first()).toBeVisible({ timeout: 60_000 }); // in view
    await page.waitForTimeout(5_000);
    const st = await apiGet<Status>("/api/status");
    expect(st.session?.camera_name).toBe(NAME);
    expect(st.session?.status).toBe("running");
    expect(st.worker.fps ?? 0).toBeGreaterThan(0);
    console.log(`processing ${st.worker.fps} pictures a second`);
    await shot(page, "phone-camera-live");
  });

  await test.step("on another page tracking goes on, but no preview pictures come", async () => {
    const a = await framesIn(page);
    await page.waitForTimeout(3_000);
    const onLive = (await framesIn(page)) - a;
    expect(onLive, "preview pictures on the Live page").toBeGreaterThan(5);
    await page.getByRole("link", { name: "People" }).first().click();
    await expect(page).toHaveURL(/\/people\/$/);
    await page.waitForTimeout(1_000); // any picture already on its way
    const b = await framesIn(page);
    await page.waitForTimeout(4_000);
    const onPeople = (await framesIn(page)) - b;
    expect(onPeople, "preview pictures on the People page").toBeLessThanOrEqual(1);
    expect((await apiGet<Status>("/api/status")).session?.status).toBe("running"); // still sending
    await page.getByRole("link", { name: "Live" }).first().click();
    const c = await framesIn(page);
    await expect.poll(async () => (await framesIn(page)) - c, { timeout: 10_000 }).toBeGreaterThan(3);
    console.log(`preview pictures in 3 s on Live: ${onLive}; in 4 s on People: ${onPeople}`);
  });

  await test.step("switch to the front camera, then stop", async () => {
    await page.getByRole("button", { name: "Use front camera" }).click();
    await expect(strip()).toContainText("sending its front camera");
    await expect(page.getByRole("button", { name: "Use back camera" })).toBeVisible();
    await page.waitForTimeout(2_000);
    expect((await apiGet<Status>("/api/status")).session?.status).toBe("running");
    await row().getByRole("button", { name: "Stop" }).click();
    await expect(page.getByText("Nothing is being tracked")).toBeVisible();
    await expect(strip()).toHaveCount(0);
    await expect(page.locator("video")).toHaveCount(0); // the camera is let go
    const last = (await apiGet<Session[]>("/api/sessions?limit=1"))[0];
    expect([last.camera_name, last.end_reason]).toEqual([NAME, "stopped"]);
  });

  await test.step("the page going away ends the session after about 10 s", async () => {
    await row().getByRole("button", { name: "Start" }).click();
    await expect(strip()).toContainText("sending its back camera");
    await expect(page.getByText("Tracking", { exact: true })).toBeVisible({ timeout: 60_000 });
    expect(problems, problems.join("\n")).toEqual([]);
    const gone = Date.now();
    await page.goto("about:blank"); // as when the tab is closed
    await expect
      .poll(async () => (await apiGet<Session[]>("/api/sessions?limit=1"))[0].end_reason, { timeout: 45_000 })
      .toBe("error");
    const last = (await apiGet<Session[]>("/api/sessions?limit=1"))[0];
    expect(last.camera_name).toBe(NAME);
    expect(last.error).toBe(`camera '${NAME}' stopped sending pictures (keep its page open, with the screen on)`);
    console.log(`ended ${((Date.now() - gone) / 1000).toFixed(0)} s after the page went away, on ${last.worker_id}`);
  });
});
