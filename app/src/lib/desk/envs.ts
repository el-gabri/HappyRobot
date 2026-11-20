import type { Env } from "@/lib/desk/types";

const SHOWN: Env[] = ["production", "development"];

/** The environments a page asked for (?env=…): production and/or development; production by default. */
export function parseEnvs(values: string[]): Env[] {
  const picked = SHOWN.filter((env) => values.includes(env));
  return picked.length ? picked : ["production"];
}
