/**
 * The Cameras form's camera menu follows the worker (added after step 7c):
 * - the worker connecting while the form is open fills the menu and picks its first camera;
 * - a new live camera takes the camera's own name until a name is typed;
 * - with no worker connected, the menu offers the cameras the last worker reported, and says so.
 *
 * Needs the backend and the dashboard running but NO worker: the test starts one and stops it. Also an
 * admin login (as for dashboard.spec.ts), and a worker computer that lists at least one camera. Listing
 * the cameras doesn't switch any on. Windows only (it stops the worker with taskkill):
 *
 *   $env:E2E_WORKER_CMD = ".venv\Scripts\python.exe -m service --backend-url http://127.0.0.1:8765 --worker-id laptop"
 *   $env:E2E_WORKER_CWD = "..\worker"      # the command runs here; it is split on spaces, so no quoted parts
 *   npx playwright test camera-list
 *
 * It saves nothing. Against a freshly started backend it also checks the form with no camera list at all.
 */

import { type ChildProcess, execSync, spawn } from "node:child_process";
import path from "node:path";

import { type Page, expect, test } from "@playwright/test";

const EMAIL = process.env.E2E_EMAIL ?? "";
const PASSWORD = process.env.E2E_PASSWORD ?? "";
const API = (process.env.E2E_API_URL ?? "http://127.0.0.1:8765").replace(/\/+$/, "");
const SHOTS = process.env.E2E_SHOTS;
const WORKER_CMD = process.env.E2E_WORKER_CMD ?? "";
const WORKER_CWD = process.env.E2E_WORKER_CWD ?? "../worker";

test.skip(!EMAIL || !PASSWORD || !WORKER_CMD, "Set E2E_EMAIL, E2E_PASSWORD and E2E_WORKER_CMD");

async function shot(page: Page, name: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true, animations: "disabled" });
}

async function apiGet<T>(page: Page, path: string): Promise<T> {
  const token = await page.evaluate(() => JSON.parse(localStorage.getItem("tracker.auth") ?? "{}").token as string);
  const r = await page.request.get(API + path, { headers: { Authorization: `Bearer ${token}` } });
  expect(r.ok(), `${path}: ${r.status()}`).toBeTruthy();
  return (await r.json()) as T;
}

type Status = {
  worker: { connected: boolean; worker_id: string | null; devices?: string[] };
  last_devices?: { worker_id: string; devices: string[] } | null;
};

let worker: ChildProcess | null = null;

function stopWorker() {
  if (worker?.pid) execSync(`C:\\Windows\\System32\\taskkill.exe /PID ${worker.pid} /T /F`, { stdio: "ignore" });
  worker = null;
}

test.afterAll(stopWorker); // also when a step fails

test("the camera menu follows the worker", async ({ page, baseURL }) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(`error: ${e.message}`));
  page.on("response", (r) => {
    if (r.status() >= 400 && baseURL && r.url().startsWith(baseURL)) problems.push(`${r.status()} ${r.url()}`);
  });
  const name = page.getByLabel("Name", { exact: true });
  const menu = page.getByLabel("Camera", { exact: true }); // the menu, or the typing box when there is no list
  const openForm = async () => {
    await page.getByRole("button", { name: "Add camera" }).click();
    await page.locator("label", { hasText: "Live camera" }).click();
    await expect(page.getByRole("radio", { name: "Live camera" })).toBeChecked();
  };

  await test.step("log in, with no worker connected", async () => {
    await page.goto("/login/");
    await page.getByLabel("Email").fill(EMAIL);
    await page.getByLabel("Password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/live\/$/);
    await expect(page.getByRole("banner"), "stop the worker before this test").toContainText("Worker not connected");
    await page.getByRole("link", { name: "Cameras" }).first().click();
    await expect(page).toHaveURL(/\/cameras\/$/);
  });

  await test.step("no worker: the form says where the cameras come from", async () => {
    await openForm();
    const known = (await apiGet<Status>(page, "/api/status")).last_devices;
    if (!known) {
      await expect(menu).toHaveJSProperty("tagName", "INPUT"); // nothing to pick from: type a name
      await expect(page.getByText("Start the worker on the computer the camera is plugged into")).toBeVisible();
      await expect(name).toHaveValue("");
    } else {
      await expect(menu).toHaveJSProperty("tagName", "SELECT");
      await expect(page.getByText(`These are the cameras ${known.worker_id} last reported`)).toBeVisible();
    }
    await shot(page, "camera-list-no-worker");
  });

  let devices: string[] = [];
  let workerId = "";
  await test.step("the worker connects while the form is open: its first camera is picked, and named", async () => {
    // Started directly, not through cmd.exe, which can't run a path like ".venv\Scripts\python.exe".
    const [exe, ...args] = WORKER_CMD.split(/\s+/);
    worker = spawn(path.resolve(WORKER_CWD, exe), args, { cwd: WORKER_CWD, stdio: "ignore" });
    await expect(page.getByRole("banner")).toContainText("Worker connected", { timeout: 120_000 });
    const st = await apiGet<Status>(page, "/api/status");
    devices = st.worker.devices ?? [];
    workerId = st.worker.worker_id ?? "";
    expect(devices.length, "the worker's computer lists no camera").toBeGreaterThan(0);
    await expect(menu).toHaveJSProperty("tagName", "SELECT");
    await expect(menu).toHaveValue(devices[0]);
    await expect(name).toHaveValue(devices[0]);
    await expect(page.getByText("The camera's own name. Change it if you like.")).toBeVisible();
    await expect(page.getByText(/on the worker's computer\./)).toBeVisible();
    await shot(page, "camera-list-worker");
  });

  await test.step("a typed name stays", async () => {
    await name.fill("E2E typed name");
    await page.locator("label", { hasText: "Video file" }).click();
    await page.locator("label", { hasText: "Live camera" }).click();
    await expect(name).toHaveValue("E2E typed name");
    await expect(page.getByText("The camera's own name. Change it if you like.")).toHaveCount(0);
    await page.getByRole("button", { name: "Cancel" }).click();
  });

  await test.step("the worker leaves: the menu still offers its cameras, and says so", async () => {
    stopWorker();
    await expect(page.getByRole("banner")).toContainText("Worker not connected", { timeout: 60_000 });
    await openForm();
    await expect(menu).toHaveJSProperty("tagName", "SELECT");
    await expect(menu).toHaveValue(devices[0]);
    await expect(name).toHaveValue(devices[0]);
    await expect(page.getByText(`No worker is connected. These are the cameras ${workerId} last reported`)).toBeVisible();
    await shot(page, "camera-list-remembered");
    await page.getByRole("button", { name: "Cancel" }).click();
  });

  expect(problems, "page errors or failed requests").toEqual([]);
});
