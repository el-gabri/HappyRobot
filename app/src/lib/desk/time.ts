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

/** The UTC instant a Chicago calendar day (YYYY-MM-DD) starts: 05:00Z in daylight time, 06:00Z otherwise. */
export function chicagoMidnight(day: string): Date {
  const [year, month, date] = day.split("-").map(Number);
  for (const offsetHours of [5, 6]) {
    const candidate = new Date(Date.UTC(year, month - 1, date, offsetHours));
    if (chicagoDay(candidate) === day && chicagoHour(candidate) === 0) return candidate;
  }
  throw new Error(`not a Chicago day: ${day}`);
}

/** YYYY-MM-DD and a real calendar day (2026-02-30 doesn't roll over into March). */
export function isRealDay(day: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return false;
  const [year, month, date] = day.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, date)).toISOString().slice(0, 10) === day;
}

/** The calendar day `days` after `day` (before, when negative), both YYYY-MM-DD. */
export function addDays(day: string, days: number): string {
  const [year, month, date] = day.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, date + days)).toISOString().slice(0, 10);
}

/** The Chicago calendar day after `day`. */
export function nextDay(day: string): string {
  return addDays(day, 1);
}

/** The Monday on or before `day` (YYYY-MM-DD): weeks run Monday to Sunday. */
export function chicagoWeekStart(day: string): string {
  const [year, month, date] = day.split("-").map(Number);
  const weekday = new Date(Date.UTC(year, month - 1, date)).getUTCDay(); // 0 is Sunday
  return addDays(day, -((weekday + 6) % 7));
}

/** A Twin timestamp (zone-less columns hold UTC) as a Date; null when absent or unreadable. */
export function parseTwinTime(value: string | null | undefined): Date | null {
  if (!value) return null;
  let text = value.trim().replace(" ", "T").replace(/(\.\d{3})\d+/, "$1");
  if (!/(Z|[+-]\d\d:?\d\d)$/i.test(text)) text += "Z";
  const instant = new Date(text);
  return Number.isNaN(instant.getTime()) ? null : instant;
}
