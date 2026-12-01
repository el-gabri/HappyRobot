import { describe, expect, it } from "vitest";
import {
  addDays,
  chicagoDay,
  chicagoHour,
  chicagoMidnight,
  chicagoWeekStart,
  isBusinessHours,
  lastChicagoDays,
  parseTwinTime,
} from "@/lib/desk/time";

describe("chicagoDay", () => {
  it("uses the Chicago calendar day, not the UTC one", () => {
    expect(chicagoDay(new Date("2026-11-20T05:30:00Z"))).toBe("2026-11-19"); // 23:30 CST
    expect(chicagoDay(new Date("2026-11-20T06:30:00Z"))).toBe("2026-11-20"); // 00:30 CST
  });

  it("follows daylight time in summer", () => {
    expect(chicagoDay(new Date("2026-07-01T04:30:00Z"))).toBe("2026-06-30"); // 23:30 CDT
    expect(chicagoDay(new Date("2026-07-01T05:30:00Z"))).toBe("2026-07-01"); // 00:30 CDT
  });
});

describe("isBusinessHours (Mon–Fri 07:00–18:00 CT)", () => {
  it.each([
    ["2026-11-20T12:59:00Z", false], // Fri 06:59 CST
    ["2026-11-20T13:00:00Z", true], //  Fri 07:00
    ["2026-11-20T23:59:00Z", true], //  Fri 17:59
    ["2026-11-21T00:00:00Z", false], // Fri 18:00
    ["2026-11-21T16:00:00Z", false], // Sat 10:00
    ["2026-11-16T14:00:00Z", true], //  Mon 08:00
  ])("%s -> %s", (iso, expected) => {
    expect(isBusinessHours(new Date(iso))).toBe(expected);
  });
});

it("chicagoHour is the Chicago wall-clock hour", () => {
  expect(chicagoHour(new Date("2026-11-20T15:30:00Z"))).toBe(9);
  expect(chicagoHour(new Date("2026-11-21T05:59:00Z"))).toBe(23);
});

it("lastChicagoDays steps back by calendar day, across the end of daylight time", () => {
  // 2026-11-03 05:30Z is Mon 2 Nov 23:30 CST; daylight time ended on Sun 1 Nov.
  expect(lastChicagoDays(new Date("2026-11-03T05:30:00Z"), 3)).toEqual(["2026-11-02", "2026-11-01", "2026-10-31"]);
});

it("parseTwinTime reads Twin timestamps as UTC, with or without a zone", () => {
  expect(parseTwinTime("2026-11-20T14:05:00.000Z")?.toISOString()).toBe("2026-11-20T14:05:00.000Z");
  expect(parseTwinTime("2026-11-19 22:29:45.714034")?.toISOString()).toBe("2026-11-19T22:29:45.714Z");
  expect(parseTwinTime(null)).toBeNull();
  expect(parseTwinTime("not a time")).toBeNull();
});

it("chicagoMidnight is the UTC instant a Chicago day starts, in standard and daylight time", () => {
  expect(chicagoMidnight("2026-11-19").toISOString()).toBe("2026-11-19T06:00:00.000Z");
  expect(chicagoMidnight("2026-07-01").toISOString()).toBe("2026-07-01T05:00:00.000Z");
  expect(chicagoMidnight("2026-11-01").toISOString()).toBe("2026-11-01T05:00:00.000Z"); // still CDT at midnight
});

describe("weeks (Monday to Sunday)", () => {
  it("addDays steps calendar days across months and years", () => {
    expect(addDays("2026-11-23", 7)).toBe("2026-11-30");
    expect(addDays("2026-03-02", -7)).toBe("2026-02-23");
    expect(addDays("2026-12-28", 7)).toBe("2027-01-04");
  });

  it("chicagoWeekStart is the Monday on or before the day", () => {
    expect(chicagoWeekStart("2026-11-23")).toBe("2026-11-23"); // a Monday
    expect(chicagoWeekStart("2026-11-29")).toBe("2026-11-23"); // a Sunday
    expect(chicagoWeekStart("2026-11-01")).toBe("2026-10-26"); // the Sunday daylight time ends
    expect(chicagoWeekStart("2027-01-03")).toBe("2026-12-28"); // across the new year
  });
});
