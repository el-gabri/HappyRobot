// Display helpers shared by pages. An empty value is a dash, never 0 or NaN (Plan 3 Global Constraints).

import { parseTwinTime } from "@/lib/desk/time";

const DASH = "—";

export function pct(rate: number | null | undefined): string {
  if (rate === null || rate === undefined || !Number.isFinite(rate)) return DASH;
  const rounded = Math.round(rate * 1000) / 10;
  return `${Number.isInteger(rounded) ? rounded.toFixed(0) : rounded.toFixed(1)}%`;
}

export function value(number: number | null | undefined): string {
  if (number === null || number === undefined || !Number.isFinite(number)) return DASH;
  return Number.isInteger(number) ? String(number) : number.toFixed(1);
}

const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });

export function money(amount: number | string | null | undefined): string {
  if (amount === null || amount === undefined || amount === "") return DASH;
  const number = Number(amount);
  return Number.isFinite(number) ? dollars.format(number) : DASH;
}

const chicago = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/Chicago",
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

/** A Twin timestamp in Chicago time, e.g. "Nov 20, 2:05 PM". */
export function chicagoTime(timestamp: string | null | undefined): string {
  const instant = parseTwinTime(timestamp);
  return instant ? chicago.format(instant) : DASH;
}

export function label(code: string | null | undefined): string {
  return code ? code.replace(/_/g, " ") : DASH;
}
