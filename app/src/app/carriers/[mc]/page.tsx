import { AppShell } from "@/components/app-shell";
import { CarrierProfileView } from "@/components/desk/carrier-profile-view";
import { requireAppUser } from "@/lib/auth";

export default async function CarrierPage({ params }: { params: Promise<{ mc: string }> }) {
  await requireAppUser();
  const { mc } = await params;
  return (
    <AppShell title="Carrier">
      <CarrierProfileView mc={mc} />
    </AppShell>
  );
}
