/**
 * Plan step 7b: a live camera on the worker's computer. Add it from the worker's camera menu, Start it, see
 * the LIVE preview and a timer, then cut the camera off and check the session ends with "stopped sending
 * pictures" (after about 10 s) and says which worker ran it.
 *
 * Needs what dashboard.spec.ts needs, plus a camera the worker can open that the test may cut off. Tested
 * with OBS Virtual Camera playing a sample clip, so no real camera is switched on:
 *
 *   $env:E2E_DEVICE = "OBS Virtual Camera"            # the name in the worker's camera menu
 *   $env:E2E_DEVICE_STOP = "C:\Windows\System32\taskkill.exe /IM obs32.exe /F"  # cuts the camera off (closes OBS)
 *   $env:E2E_WORKER_ID = "laptop"                      # optional: the worker expected to run it
 *   npx playwright test live-camera
 *
 * Start OBS's Virtual Camera again before a re-run. It leaves the "E2E Live" camera; to remove it:
 *   cd ..\backend; .venv\Scripts\python -m app.cli purge-camera --name "E2E Live" --yes
 */

import { execSync } from "node:child_process";

import { type Page, expect, test } from "@playwright/test";

const EMAIL = process.env.E2E_EMAIL ?? "";
const PASSWORD = process.env.E2E_PASSWORD ?? "";
const API = (process.env.E2E_API_URL ?? "http://127.0.0.1:8765").replace(/\/+$/, "");
const SHOTS = process.env.E2E_SHOTS;
const DEVICE = process.env.E2E_DEVICE ?? "";
const STOP = process.env.E2E_DEVICE_STOP ?? "";
const WORKER = process.env.E2E_WORKER_ID;
const NAME = "E2E Live";

test.skip(!EMAIL || !PASSWORD || !DEVICE || !STOP, "Set E2E_EMAIL, E2E_PASSWORD, E2E_DEVICE and E2E_DEVICE_STOP");

async function shot(page: Page, name: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true, animations: "disabled" }); // no half-done fades
}

async function apiGet<T>(page: Page, path: string): Promise<T> {
  const token = await page.evaluate(() => JSON.parse(localStorage.getItem("tracker.auth") ?? "{}").token as string);
  const r = await page.request.get(API + path, { headers: { Authorization: `Bearer ${token}` } });
  expect(r.ok(), `${path}: ${r.status()}`).toBeTruthy();
  return (await r.json()) as T;
}

type Session = { camera_name: string; end_reason: string | null; error: string | null; worker_id: string | null; worker_device: string | null };

test("a live camera: start, preview, and the camera stopping", async ({ page, baseURL }) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(`error: ${e.message}`));
  page.on("response", (r) => {
    if (r.status() >= 400 && baseURL && r.url().startsWith(baseURL)) problems.push(`${r.status()} ${r.url()}`);
  });

  await test.step("log in", async () => {
    await page.goto("/login/");
    await page.getByLabel("Email").fill(EMAIL);
    await page.getByLabel("Password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/live\/$/);
    await expect(page.getByRole("banner")).toContainText("Worker connected");
  });

  await test.step("add it from the worker's camera menu", async () => {
    await page.getByRole("link", { name: "Cameras" }).first().click();
    await expect(page).toHaveURL(/\/cameras\/$/);
    const cameras = await apiGet<{ name: string }[]>(page, "/api/cameras");
    if (!cameras.some((c) => c.name === NAME)) {
      await page.getByRole("button", { name: "Add camera" }).click();
      const name = page.getByLabel("Name", { exact: true });
      await name.fill(NAME);
      await page.locator("label", { hasText: "Live camera" }).click();
      await expect(page.getByRole("radio", { name: "Live camera" })).toBeChecked();
      const menu = page.getByLabel("Camera", { exact: true });
      await expect(menu.locator("option", { hasText: DEVICE })).toHaveCount(1); // reported by the worker
      await menu.selectOption(DEVICE);
      await shot(page, "live-camera-form");
      await page.getByRole("button", { name: "Add camera" }).last().click();
      await expect(name).toBeHidden();
    }
    const row = page.getByRole("row").filter({ hasText: NAME });
    await expect(row).toContainText("Camera");
    await expect(row).toContainText(DEVICE);
    await expect(row).not.toContainText("Not connected"); // the worker has it
  });

  await test.step("start: LIVE preview, a person and a ticking timer", async () => {
    await page.getByRole("link", { name: "Live" }).click();
    const row = page.getByRole("listitem").filter({ hasText: NAME });
    await expect(row).toContainText(`Live camera · ${DEVICE}`);
    const stop = row.getByRole("button", { name: "Stop" });
    if (await stop.count()) await stop.click(); // left running by an earlier attempt
    await row.getByRole("button", { name: /Start|Switch/ }).click();
    await expect(page.getByRole("banner")).toContainText(`Tracking ${NAME}`, { timeout: 60_000 });
    await expect(page.getByRole("img", { name: `Live view of ${NAME}` })).toBeVisible({ timeout: 60_000 });
    await expect(page.getByText("LIVE", { exact: true })).toBeVisible();
    const people = page.locator("section", { has: page.getByRole("heading", { name: "In view", exact: true }) }).getByRole("listitem");
    await expect(people.first()).toBeVisible({ timeout: 60_000 });
    const before = await people.first().innerText();
    await expect.poll(() => people.first().innerText(), { timeout: 10_000 }).not.toBe(before);
    await shot(page, "live-camera-running");
    const [s] = await apiGet<Session[]>(page, "/api/sessions?limit=1");
    expect(s.camera_name).toBe(NAME);
    expect(s.worker_id).toBeTruthy();
    if (WORKER) expect(s.worker_id).toBe(WORKER);
  });

  await test.step("the camera stops: the session ends with an error", async () => {
    execSync(STOP, { stdio: "inherit" });
    const lastRun = page.getByText(`Last run: ${NAME} ended with an error: camera '${DEVICE}' stopped sending pictures`);
    await expect(lastRun).toBeVisible({ timeout: 40_000 });
    const [s] = await apiGet<Session[]>(page, "/api/sessions?limit=1");
    expect(s).toMatchObject({ camera_name: NAME, end_reason: "error" });
    await expect(lastRun).toContainText(`Ran on ${s.worker_id}`);
    await expect(page.getByText("LIVE", { exact: true })).toHaveCount(0);
    await shot(page, "live-camera-stopped");
  });

  expect(problems).toEqual([]);
});
