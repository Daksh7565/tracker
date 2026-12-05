"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { Button, ErrorNote } from "@/components/ui";
import { api } from "@/lib/api";
import { saveSession, useToken } from "@/lib/auth";

export default function LoginPage() {
  const token = useToken();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (token) router.replace("/live/");
  }, [token, router]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ access_token: string; expires_in: number }>("/api/auth/login", {
        method: "POST",
        body: { email: email.trim(), password },
      });
      saveSession(r.access_token, r.expires_in, email.trim());
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-lg border border-hairline bg-surface p-6">
        <h1 className="text-xl font-semibold">Office Activity Tracker</h1>
        <p className="mt-1 text-sm text-ink-2">Log in with your admin account.</p>
        <label className="mt-6 block text-sm font-medium" htmlFor="email">
          Email
        </label>
        <input
          id="email"
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="mt-1 h-10 w-full rounded-md border border-hairline px-3 text-sm outline-none focus:border-ink"
        />
        <label className="mt-4 block text-sm font-medium" htmlFor="password">
          Password
        </label>
        <input
          id="password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className="mt-1 h-10 w-full rounded-md border border-hairline px-3 text-sm outline-none focus:border-ink"
        />
        <ErrorNote error={error} className="mt-4" />
        <Button type="submit" variant="primary" busy={busy} className="mt-6 w-full">
          Log in
        </Button>
      </form>
    </main>
  );
}
