import { AppShell } from "@/components/app-shell";
import { SettingsView } from "@/components/desk/settings-view";
import { requireAppUser } from "@/lib/auth";

export default async function SettingsPage() {
  await requireAppUser();
  return (
    <AppShell title="Settings">
      <SettingsView />
    </AppShell>
  );
}
