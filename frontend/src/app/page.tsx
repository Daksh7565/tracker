import { ArrowDown, EyeOff, FingerprintPattern, Handshake, ListChecks, ScanFace, UserRound } from "lucide-react";
import Link from "next/link";

import { Logo } from "@/components/Logo";
import { Flow } from "@/components/home/Flow";
import { DashboardLink, HomeNav } from "@/components/home/HomeNav";
import { LiveMockup } from "@/components/home/LiveMockup";
import { STATE_COLOR, STATE_LABEL } from "@/lib/states";

// The public Home page (decided 2026-12-05): what the tracker does and how, before anyone logs in.
// It shows no data, so it is safe to serve to anyone.

const STATE_CARDS = [
  {
    state: "working",
    counts: "Active",
    rule: "At a desk and using it: hands near a laptop, keyboard, mouse or monitor, sitting or standing. Writing at the desk counts too.",
  },
  { state: "phone", counts: "Inactive", rule: "A phone in the hand or held to the face, even while walking." },
  {
    state: "idle",
    counts: "Inactive",
    rule: "In view but neither working nor on the phone: leaning back, turned away from the desk, or walking past it.",
  },
  {
    state: "away",
    counts: "Inactive",
    rule: "Out of view for more than 5 seconds. It counts for at most 30 minutes per absence; after that the person has left for the day.",
  },
] as const;

const PRIVACY = [
  {
    icon: UserRound,
    title: "No names",
    text: "People appear as Person 1, Person 2 and so on. In this phase there is nowhere to type a name.",
  },
  {
    icon: EyeOff,
    title: "No video kept",
    text: "Frames are analysed and dropped. Only time segments are saved; the live view is shown, never recorded.",
  },
  {
    icon: FingerprintPattern,
    title: "Faces as numbers",
    text: "To recognise someone again, the worker keeps 128 numbers per face, plus one small face thumbnail per person so admins can tell people apart.",
  },
  {
    icon: Handshake,
    title: "Consent first",
    text: "Office cameras are used only after the people in view have agreed. Until then: test videos and test cameras.",
  },
];

export default function Home() {
  return (
    <div className="bg-surface">
      <HomeNav />
      <main>
        <Hero />
        <section id="how" className="scroll-mt-16 border-t border-hairline bg-page py-20 md:py-28">
          <div className="mx-auto max-w-6xl px-6">
            <SectionTitle
              eyebrow="How it works"
              title="From camera to dashboard in five steps"
              sub="Every frame goes through the same five steps. Click a step to read what happens there."
            />
            <div className="mt-14">
              <Flow />
            </div>
          </div>
        </section>
        <States />
        <Privacy />
        <Closing />
      </main>
      <Footer />
    </div>
  );
}

function Hero() {
  return (
    <section className="relative overflow-hidden">
      <div aria-hidden className="bg-grid absolute inset-0 [mask-image:radial-gradient(ellipse_at_top,black_30%,transparent_75%)]" />
      <div aria-hidden className="absolute -top-40 right-[-10%] size-[640px] rounded-full bg-brand/10 blur-3xl" />
      <div className="relative mx-auto grid max-w-6xl items-center gap-14 px-6 pt-16 pb-24 md:pt-24 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
        <div>
          <span className="inline-flex items-center gap-2 rounded-full border border-brand/20 bg-brand-soft px-3 py-1 text-xs font-medium text-brand">
            <span aria-hidden className="size-1.5 rounded-full bg-brand" />
            Phase 1 pilot
          </span>
          <h1 className="mt-5 text-4xl leading-[1.08] font-semibold tracking-tight text-balance md:text-5xl lg:text-[56px]">
            See where the{" "}
            <span className="bg-gradient-to-r from-brand to-[#9b8cff] bg-clip-text text-transparent">working day</span> goes.
          </h1>
          <p className="mt-5 max-w-xl text-lg leading-relaxed text-ink-2">
            Point a camera at the desks. An AI worker tells working, on the phone, idle and away apart for everyone in
            view, and the dashboard adds up the time. People stay anonymous.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <DashboardLink size="lg" />
            <a
              href="#how"
              className="inline-flex h-11 items-center gap-2 rounded-lg border border-hairline bg-surface px-5 font-medium shadow-card hover:bg-wash focus-visible:outline-2 focus-visible:outline-brand"
            >
              How it works
              <ArrowDown className="size-4" aria-hidden />
            </a>
          </div>
          <ul className="mt-10 flex flex-col gap-3 text-sm text-ink-2 sm:flex-row sm:flex-wrap sm:gap-x-6">
            {[
              { icon: ListChecks, text: "Four activity states" },
              { icon: ScanFace, text: "Recognised across days" },
              { icon: EyeOff, text: "No video stored" },
            ].map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-center gap-2">
                <Icon className="size-4 shrink-0 text-brand" aria-hidden />
                {text}
              </li>
            ))}
          </ul>
        </div>
        <LiveMockup />
      </div>
    </section>
  );
}

function SectionTitle({ eyebrow, title, sub, dark }: { eyebrow: string; title: string; sub: string; dark?: boolean }) {
  return (
    <div className="max-w-2xl">
      <p className={dark ? "text-sm font-semibold text-[#a99bff]" : "text-sm font-semibold text-brand"}>{eyebrow}</p>
      <h2 className="mt-2 text-3xl font-semibold tracking-tight text-balance md:text-4xl">{title}</h2>
      <p className={dark ? "mt-4 text-lg leading-relaxed text-nav-ink" : "mt-4 text-lg leading-relaxed text-ink-2"}>{sub}</p>
    </div>
  );
}

function States() {
  return (
    <section id="states" className="scroll-mt-16 py-20 md:py-28">
      <div className="mx-auto max-w-6xl px-6">
        <SectionTitle
          eyebrow="Activity states"
          title="Four states, one clear number"
          sub="While a person is tracked, each moment of their day counts towards exactly one state."
        />
        <ul className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {STATE_CARDS.map((c) => (
            <li key={c.state} className="relative overflow-hidden rounded-xl border border-hairline bg-surface p-5 shadow-card">
              <span aria-hidden className="absolute inset-x-0 top-0 h-1" style={{ background: STATE_COLOR[c.state] }} />
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-2 font-semibold">
                  <span aria-hidden className="size-2.5 rounded-full" style={{ background: STATE_COLOR[c.state] }} />
                  {STATE_LABEL[c.state]}
                </span>
                <span
                  className={
                    c.counts === "Active"
                      ? "rounded-full bg-good/10 px-2 py-0.5 text-xs font-medium text-good-text"
                      : "rounded-full bg-wash px-2 py-0.5 text-xs font-medium text-ink-2"
                  }
                >
                  {c.counts}
                </span>
              </div>
              <p className="mt-3 text-sm leading-relaxed text-ink-2">{c.rule}</p>
            </li>
          ))}
        </ul>
        <div className="mt-6 flex flex-col gap-4 rounded-xl border border-hairline bg-page p-5 md:flex-row md:items-center md:justify-between">
          <p className="font-medium">
            Active % <span className="text-ink-2">=</span> Working <span className="text-ink-2">÷</span> (Working + On phone + Idle + Away)
          </p>
          <p className="text-sm text-ink-2">Camera off or worker stopped: not monitored, counted in neither.</p>
        </div>
      </div>
    </section>
  );
}

function Privacy() {
  return (
    <section id="privacy" className="scroll-mt-16 bg-nav py-20 text-white md:py-28">
      <div className="mx-auto max-w-6xl px-6">
        <SectionTitle
          dark
          eyebrow="Privacy"
          title="Built to count time, not to keep footage"
          sub="The tracker needs to know what someone is doing, not their name, and never what is on their screen."
        />
        <ul className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {PRIVACY.map(({ icon: Icon, title, text }) => (
            <li key={title} className="rounded-xl border border-white/10 bg-nav-2 p-5">
              <span className="flex size-10 items-center justify-center rounded-lg bg-white/10 text-[#a99bff]">
                <Icon className="size-5" aria-hidden />
              </span>
              <h3 className="mt-4 font-semibold">{title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-nav-ink">{text}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function Closing() {
  return (
    <section className="py-20 md:py-24">
      <div className="mx-auto max-w-6xl px-6">
        <div className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-[#4a35c8] via-brand to-[#7d6bff] px-8 py-12 text-white md:px-14 md:py-16">
          <div aria-hidden className="bg-grid absolute inset-0 opacity-20 invert" />
          <div className="relative flex flex-col gap-6 md:flex-row md:items-center md:justify-between">
            <div>
              <h2 className="text-3xl font-semibold tracking-tight">Ready to see today&apos;s numbers?</h2>
              <p className="mt-3 max-w-lg text-white/80">Log in with your admin account to open the live view, people and daily totals.</p>
            </div>
            <DashboardLink size="lg" tone="white" />
          </div>
        </div>
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer className="border-t border-hairline">
      <div className="mx-auto flex max-w-6xl flex-col gap-4 px-6 py-8 text-sm text-ink-2 md:flex-row md:items-center md:justify-between">
        <div className="flex items-center gap-3">
          <Logo />
        </div>
        <p>Phase 1 pilot · for internal use</p>
        <nav aria-label="Footer" className="flex gap-5">
          <a href="#how" className="hover:text-ink">
            How it works
          </a>
          <a href="#states" className="hover:text-ink">
            States
          </a>
          <a href="#privacy" className="hover:text-ink">
            Privacy
          </a>
          <Link href="/login/" className="hover:text-ink">
            Log in
          </Link>
        </nav>
      </div>
    </footer>
  );
}
