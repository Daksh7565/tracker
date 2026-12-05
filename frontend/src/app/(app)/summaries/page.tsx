import { Sparkles } from "lucide-react";

import { ComingSoon } from "@/components/ComingSoon";

export default function SummariesPage() {
  return (
    <ComingSoon title="AI summaries" icon={Sparkles}>
      <p>A short written summary of each day: who was active when, and what changed from other days.</p>
      <p>Planned after phase 1.</p>
    </ComingSoon>
  );
}
