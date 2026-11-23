import { Suspense } from "react";

import { AppShell } from "@/components/app-shell";
import { OverviewView } from "@/components/desk/overview-view";
import { requireAppUser } from "@/lib/auth";

export default async function OverviewPage() {
  await requireAppUser();
  return (
    <AppShell title="Overview">
      <Suspense>
        <OverviewView />
      </Suspense>
    </AppShell>
  );
}
