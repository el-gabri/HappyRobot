import type { Env } from "@/lib/desk/types";

const SHOWN: Env[] = ["production", "development"];

/** The environments a page asked for (?env=…): production and/or development; production by default. */
export function parseEnvs(values: string[]): Env[] {
  const picked = SHOWN.filter((env) => values.includes(env));
  return picked.length ? picked : ["production"];
}

/** A sidebar link that keeps the page's environments (?env=...) and drops every other parameter. */
export function withEnvs(href: string, search: string): string {
  const envs = new URLSearchParams(search).getAll("env");
  if (envs.length === 0) return href;
  return `${href}?${new URLSearchParams(envs.map((env) => ["env", env])).toString()}`;
}
