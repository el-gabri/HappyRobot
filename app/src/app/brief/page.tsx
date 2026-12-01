import { Suspense } from "react";

import { AppShell } from "@/components/app-shell";
import { BriefView } from "@/components/desk/brief-view";
import { requireAppUser } from "@/lib/auth";

export default async function BriefPage() {
  await requireAppUser();
  return (
    <AppShell title="Monday brief">
      <Suspense>
        <BriefView />
      </Suspense>
    </AppShell>
  );
}
