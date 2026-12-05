"use client";

import { ArrowLeft, EyeOff, ListChecks, ScanFace } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { Logo } from "@/components/Logo";
import { Button, ErrorNote } from "@/components/ui";
import { api } from "@/lib/api";
import { saveSession, useToken } from "@/lib/auth";

const INPUT =
  "mt-1.5 h-11 w-full rounded-lg border border-hairline bg-surface px-3.5 text-sm shadow-card outline-none focus:border-brand focus:ring-4 focus:ring-brand/15";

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
    <div className="grid min-h-screen bg-surface lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <aside className="relative hidden overflow-hidden bg-nav p-12 text-white lg:flex lg:flex-col">
        <div aria-hidden className="bg-grid absolute inset-0 opacity-30 invert" />
        <div aria-hidden className="absolute -bottom-40 -left-40 size-[520px] rounded-full bg-brand/30 blur-3xl" />
        <div className="relative">
          <Logo tone="dark" />
        </div>
        <div className="relative mt-auto max-w-md">
          <h2 className="text-3xl leading-tight font-semibold tracking-tight">Working, on the phone, idle or away, and for how long.</h2>
          <ul className="mt-8 space-y-4 text-nav-ink">
            {[
              { icon: ListChecks, text: "Four activity states, worked out several times a second" },
              { icon: ScanFace, text: "Anonymous people, recognised again across days" },
              { icon: EyeOff, text: "Time is saved, video never is" },
            ].map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-center gap-3">
                <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-white/10 text-[#a99bff]">
                  <Icon className="size-4" aria-hidden />
                </span>
                {text}
              </li>
            ))}
          </ul>
        </div>
        <p className="relative mt-12 text-xs text-nav-ink">Phase 1 pilot · for internal use</p>
      </aside>

      <main className="flex flex-col px-6 py-8 sm:px-12">
        <div className="flex items-center justify-between">
          <Link href="/" className="inline-flex items-center gap-1.5 text-sm text-ink-2 hover:text-ink">
            <ArrowLeft className="size-4" aria-hidden />
            How it works
          </Link>
          <span className="lg:hidden">
            <Logo />
          </span>
        </div>
        <div className="flex flex-1 items-center justify-center py-12">
          <form onSubmit={submit} className="w-full max-w-sm">
            <h1 className="text-2xl font-semibold tracking-tight">Log in</h1>
            <p className="mt-1.5 text-sm text-ink-2">Use your admin account to open the dashboard.</p>
            <label className="mt-8 block text-sm font-medium" htmlFor="email">
              Email
            </label>
            <input
              id="email"
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@company.com"
              className={INPUT}
            />
            <label className="mt-5 block text-sm font-medium" htmlFor="password">
              Password
            </label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={INPUT}
            />
            <ErrorNote error={error} className="mt-5" />
            <Button type="submit" variant="primary" busy={busy} className="mt-7 h-11 w-full">
              Log in
            </Button>
            <p className="mt-6 text-center text-xs text-ink-2">Admin accounts are created by whoever runs the backend.</p>
          </form>
        </div>
      </main>
    </div>
  );
}
