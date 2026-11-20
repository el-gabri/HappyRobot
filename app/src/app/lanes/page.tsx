import { Suspense } from "react";

import { AppShell } from "@/components/app-shell";
import { LanesView } from "@/components/desk/lanes-view";
import { requireAppUser } from "@/lib/auth";

export default async function LanesPage() {
  await requireAppUser();
  return (
    <AppShell title="Lanes">
      <Suspense>
        <LanesView />
      </Suspense>
    </AppShell>
  );
}
