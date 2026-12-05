import type { LucideIcon } from "lucide-react";

import { Card, PageTitle, Pill } from "./ui";

/** A page that is planned but not built yet. The icon is drawn here, on the server, not passed on. */
export function ComingSoon({ title, icon: Icon, children }: { title: string; icon: LucideIcon; children: React.ReactNode }) {
  return (
    <>
      <PageTitle title={title} />
      <Card className="relative max-w-3xl overflow-hidden p-8">
        <div aria-hidden className="absolute -top-24 -right-24 size-64 rounded-full bg-brand/10 blur-3xl" />
        <div className="relative flex flex-col gap-5 sm:flex-row sm:items-start">
          <span className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-brand-soft text-brand">
            <Icon className="size-6" aria-hidden />
          </span>
          <div>
            <Pill tone="brand">Coming soon</Pill>
            <div className="mt-3 space-y-2 leading-relaxed text-ink-2">{children}</div>
          </div>
        </div>
      </Card>
    </>
  );
}
