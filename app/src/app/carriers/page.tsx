import { AppShell } from "@/components/app-shell";
import { CarriersView } from "@/components/desk/carriers-view";
import { requireAppUser } from "@/lib/auth";

export default async function CarriersPage() {
  await requireAppUser();
  return (
    <AppShell title="Carriers">
      <CarriersView />
    </AppShell>
  );
}
