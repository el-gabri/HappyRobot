// Chicago is the brokerage's clock (spec §17): days, hours and business hours are Chicago wall time.

const TIME_ZONE = "America/Chicago";

const dayFormat = new Intl.DateTimeFormat("en-CA", {
  timeZone: TIME_ZONE,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

const clockFormat = new Intl.DateTimeFormat("en-US", {
  timeZone: TIME_ZONE,
  weekday: "short",
  hour: "2-digit",
  hourCycle: "h23",
});

/** The Chicago calendar day of an instant, as YYYY-MM-DD. */
export function chicagoDay(instant: Date): string {
  return dayFormat.format(instant);
}

function clock(instant: Date): { weekday: string; hour: number } {
  const parts = Object.fromEntries(clockFormat.formatToParts(instant).map((part) => [part.type, part.value]));
  return { weekday: parts.weekday, hour: Number(parts.hour) };
}

/** The Chicago wall-clock hour (0–23). */
export function chicagoHour(instant: Date): number {
  return clock(instant).hour;
}

/** Mon–Fri 07:00–18:00 Chicago time. */
export function isBusinessHours(instant: Date): boolean {
  const { weekday, hour } = clock(instant);
  if (weekday === "Sat" || weekday === "Sun") return false;
  return hour >= 7 && hour < 18;
}

/** The last `count` Chicago calendar days, today first, stepping by calendar day (DST-safe). */
export function lastChicagoDays(now: Date, count: number): string[] {
  const [year, month, day] = chicagoDay(now).split("-").map(Number);
  return Array.from({ length: count }, (_, back) =>
    new Date(Date.UTC(year, month - 1, day - back)).toISOString().slice(0, 10)
  );
}

/** A Twin timestamp (zone-less columns hold UTC) as a Date; null when absent or unreadable. */
export function parseTwinTime(value: string | null | undefined): Date | null {
  if (!value) return null;
  let text = value.trim().replace(" ", "T").replace(/(\.\d{3})\d+/, "$1");
  if (!/(Z|[+-]\d\d:?\d\d)$/i.test(text)) text += "Z";
  const instant = new Date(text);
  return Number.isNaN(instant.getTime()) ? null : instant;
}
