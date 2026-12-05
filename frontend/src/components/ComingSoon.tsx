import { Card, PageTitle } from "./ui";

export function ComingSoon({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <>
      <PageTitle title={title} />
      <Card className="max-w-2xl p-6">
        <span className="rounded bg-wash px-2 py-0.5 text-xs font-medium text-ink-2">Coming soon</span>
        <div className="mt-3 space-y-2 text-sm text-ink-2">{children}</div>
      </Card>
    </>
  );
}
