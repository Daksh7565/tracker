"use client";

import { clearSession, getToken } from "./auth";

// Set NEXT_PUBLIC_API_URL when building for Render; on the laptop the backend is on port 8765.
export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8765").replace(/\/+$/, "");
export const WS_URL = API_URL.replace(/^http/, "ws") + "/ws/live";
export const CAMERA_WS_URL = API_URL.replace(/^http/, "ws") + "/ws/camera";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(API_URL + path, {
      method: init.method ?? "GET",
      headers,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch {
    throw new ApiError(0, "Can't reach the backend. Is it running?");
  }
  if (res.status === 401 && token) clearSession(); // expired or revoked: back to the login page
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = body.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      // not JSON: keep the status text
    }
    throw new ApiError(res.status, detail);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export const fetcher = <T>(path: string) => api<T>(path);

// Thumbnails need the login header, so they can't be plain <img src> URLs: fetch once, keep a blob URL.
const thumbs = new Map<string, Promise<string | null>>();

export function thumbnailUrl(personId: string): Promise<string | null> {
  let p = thumbs.get(personId);
  if (!p) {
    p = (async () => {
      const token = getToken();
      try {
        const res = await fetch(`${API_URL}/api/people/${personId}/thumbnail`, {
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        });
        return res.ok ? URL.createObjectURL(await res.blob()) : null;
      } catch {
        thumbs.delete(personId); // try again next time
        return null;
      }
    })();
    thumbs.set(personId, p);
  }
  return p;
}
