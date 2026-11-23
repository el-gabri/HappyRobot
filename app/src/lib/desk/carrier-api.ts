import "server-only";

import type { TmsState } from "@/lib/desk/types";

// The Carrier Sales API's admin routes, called with the app's own admin key (CARRIER_ADMIN_KEY).

export class CarrierApiUnavailable extends Error {}

export type ApiHealth = {
  ok: boolean;
  tms: {
    circuit: string;
    forced_reason: string | null;
    board_size: number;
    board_age_s: number | null;
    totals?: Record<string, number>;
  };
  twin?: { queue_depth: number; dropped: number };
  fmcsa?: { cache_entries: number };
};

const TIMEOUT_MS = 5000;

function config(): { base: string; key: string } {
  const base = process.env.CARRIER_API_URL?.trim().replace(/\/+$/, "");
  const key = process.env.CARRIER_ADMIN_KEY?.trim();
  if (!base || !key) throw new CarrierApiUnavailable("CARRIER_API_URL or CARRIER_ADMIN_KEY is not set.");
  return { base, key };
}

async function call(path: string, init: RequestInit = {}): Promise<unknown> {
  const { base, key } = config();
  let response: Response;
  try {
    response = await fetch(`${base}${path}`, {
      ...init,
      headers: { ...init.headers, authorization: `Bearer ${key}` },
      cache: "no-store",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch (error) {
    throw new CarrierApiUnavailable(`Carrier Sales API unreachable: ${error instanceof Error ? error.name : "error"}`);
  }
  if (!response.ok) throw new CarrierApiUnavailable(`Carrier Sales API answered ${response.status}.`);
  return response.json();
}

/** TMS circuit, maintenance flag and board freshness, as the API sees them now. */
export async function getHealth(): Promise<ApiHealth> {
  return (await call("/v1/admin/health")) as ApiHealth;
}

/**
 * Switch TMS maintenance mode. While it's on, the API answers every load search and booking with
 * "TMS unavailable" (callers get a callback). It answers with its health after the change.
 */
export async function setMaintenance(enabled: boolean, reason: string): Promise<ApiHealth> {
  return (await call("/v1/admin/tms/maintenance", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ enabled, reason }),
  })) as ApiHealth;
}

/** The part of the API's health the pages show. */
export function tmsState(health: ApiHealth): TmsState {
  return {
    circuit: health.tms.circuit,
    maintenance: health.tms.forced_reason,
    boardSize: health.tms.board_size,
    boardAgeS: health.tms.board_age_s,
  };
}
