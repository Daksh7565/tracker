import { Bell } from "lucide-react";

import { ComingSoon } from "@/components/ComingSoon";

export default function AlertsPage() {
  return (
    <ComingSoon title="Alerts" icon={Bell}>
      <p>Notices when something needs attention, for example someone idle or on the phone for a long stretch.</p>
      <p>Planned after phase 1, once the activity rules have been checked on your own office clips.</p>
    </ComingSoon>
  );
}
