import { describe, expect, it } from "vitest";
import { chicagoDay, chicagoHour, chicagoMidnight, isBusinessHours, lastChicagoDays, parseTwinTime } from "@/lib/desk/time";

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
