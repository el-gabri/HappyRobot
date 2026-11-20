import { Suspense } from "react";

import { AppShell } from "@/components/app-shell";
import { QueueView } from "@/components/desk/queue-view";
import { requireAppUser } from "@/lib/auth";

export default async function QueuePage() {
  await requireAppUser();
  return (
    <AppShell title="Senior Rep Queue">
      <Suspense>
        <QueueView />
      </Suspense>
    </AppShell>
  );
}
