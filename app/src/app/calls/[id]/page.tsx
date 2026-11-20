import { AppShell } from "@/components/app-shell";
import { CallDetailView } from "@/components/desk/call-detail-view";
import { requireAppUser } from "@/lib/auth";

export default async function CallPage({ params }: { params: Promise<{ id: string }> }) {
  await requireAppUser();
  const { id } = await params;
  return (
    <AppShell title="Call">
      <CallDetailView id={id} />
    </AppShell>
  );
}
