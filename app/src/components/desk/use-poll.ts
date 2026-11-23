"use client";

import useSWR from "swr";

/** Every page refreshes its data on this cadence (spec §15: 5–10 s). */
export const REFRESH_MS = 7000;

export class FetchError extends Error {
  constructor(readonly status: number) {
    super(`request failed (${status})`);
  }
}

async function fetchJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { cache: "no-store" });
  if (response.status === 401) {
    // The session ended: send the user through sign-in again.
    window.location.href = "/login";
  }
  if (!response.ok) throw new FetchError(response.status);
  return (await response.json()) as T;
}

/**
 * Poll one of the app's own routes. On an error the last good data stays on screen
 * (keepPreviousData), and `error` drives the "data unavailable" banner.
 */
export function usePoll<T>(url: string | null) {
  return useSWR<T, FetchError>(url, fetchJson, {
    refreshInterval: REFRESH_MS,
    keepPreviousData: true,
    revalidateOnFocus: true,
  });
}
