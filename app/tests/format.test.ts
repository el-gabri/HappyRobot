import { expect, it } from "vitest";
import { chicagoTime, money, pct, value } from "@/lib/desk/format";

it("shows an empty rate as a dash, never 0% or NaN", () => {
  expect(pct(null)).toBe("—");
  expect(pct(0)).toBe("0%");
  expect(pct(2 / 3)).toBe("66.7%");
  expect(pct(-0.0512)).toBe("-5.1%");
});

it("shows an empty number as a dash and rounds averages to one decimal", () => {
  expect(value(null)).toBe("—");
  expect(value(4 / 3)).toBe("1.3");
  expect(value(12)).toBe("12");
});

it("formats dollars and Chicago times for ops", () => {
  expect(money(1613)).toBe("$1,613");
  expect(money(null)).toBe("—");
  expect(chicagoTime("2026-11-20T20:05:00.000Z")).toBe("Nov 20, 2:05 PM");
  expect(chicagoTime(null)).toBe("—");
});
