import { describe, expect, it } from "vitest";

const files = import.meta.glob("/src/**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const src = (p: string) => files[`/src/${p}`] ?? "";

/** Thresholds live in the backend and arrive with each page; the UI keeps no copy or fallback. */
const FORBIDDEN: [string, RegExp][] = [
  ["components/field-logs/field-log-format.ts", /pct < ?(50|90)|pct <= ?125|MM_LEGEND/],
  ["components/forecast/AccuracyTable.tsx", /a <= ?(10|25)/],
  ["pages/Forecast.tsx", /more than 25%|more than 10%/],
  ["components/forecast/outlook-cards.tsx", /k\.value (>=|<) ?90/],
];

describe("no business thresholds in the desk", () => {
  it.each(FORBIDDEN)("%s has no %s", (file, pattern) => {
    expect(src(file).length).toBeGreaterThan(0);
    expect(src(file)).not.toMatch(pattern);
  });
});
