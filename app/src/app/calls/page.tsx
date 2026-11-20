import { Suspense } from "react";

import { AppShell } from "@/components/app-shell";
import { CallsView } from "@/components/desk/calls-view";
import { requireAppUser } from "@/lib/auth";

export default async function CallsPage() {
  await requireAppUser();
  return (
    <AppShell title="Calls">
      <Suspense>
        <CallsView />
      </Suspense>
    </AppShell>
  );
}
