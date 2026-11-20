"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { Button } from "@/components/ui/button";

/** Production only by default; ops can add development test calls (spec §20 item 10). */
export function useEnvs(): { envs: string[]; withDevelopment: boolean; query: string } {
  const params = useSearchParams();
  const withDevelopment = params.getAll("env").includes("development");
  const envs = withDevelopment ? ["production", "development"] : ["production"];
  return { envs, withDevelopment, query: envs.map((env) => `env=${env}`).join("&") };
}

export function EnvToggle() {
  const { withDevelopment } = useEnvs();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  function toggle() {
    const next = new URLSearchParams(params);
    next.delete("env");
    if (!withDevelopment) {
      next.append("env", "production");
      next.append("env", "development");
    }
    const query = next.toString();
    router.replace(query ? `${pathname}?${query}` : pathname);
  }

  return (
    <Button variant={withDevelopment ? "default" : "outline"} size="sm" onClick={toggle}>
      {withDevelopment ? "Production + development" : "Production only"}
    </Button>
  );
}
