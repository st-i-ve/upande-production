import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Cycles } from "@/pages/Cycles";
import * as api from "@/lib/api";
import type { Cycle } from "@/lib/api";
import { CycleGantt } from "@/components/cycles/CycleGantt";
import { expiryLabel, type CycleExpiry } from "@/lib/cycle-expiry-api";
import { renderPage } from "./testkit";

const expiryRows = vi.fn();
vi.mock("@/lib/frappe", async (orig) => {
  const real = await orig<typeof import("@/lib/frappe")>();
  return {
    ...real,
    call: (method: string, args: Record<string, unknown>) =>
      method.endsWith(".cycle_expiry") ? Promise.resolve({ rows: expiryRows() }) : real.call(method, args),
  };
});
vi.mock("@/lib/api", async (orig) => ({
  ...(await orig<typeof api>()),
  listCycles: vi.fn(),
  listUnits: vi.fn(),
}));

const base = {
  title: "t", item: "Hass", cycle_type: "Season", expected_harvest_start: null, expected_harvest_end: null, protocol: null,
  status: "Active", area_ha: 1, previous_cycle: null,
};
const cycles = [
  { ...base, name: "CY-LATE", unit: "Block A", start_date: "2026-01-05" },
  { ...base, name: "CY-SOON", unit: "Block B", start_date: "2026-06-01" },
  { ...base, name: "CY-FINE", unit: "Block C", start_date: "2026-09-01" },
  { ...base, name: "CY-NONE", unit: "Block D", start_date: "2026-09-01", variety: "Hass V" },
] as unknown as Cycle[];

const daysFromToday = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const row = (cycle: string, extra: Partial<CycleExpiry>): CycleExpiry => ({
  cycle, unit: "Block", variety: null, expected_end: null, source: null, overdue_days: 0, level: "ok", missing: false, ...extra,
});
const ROWS: CycleExpiry[] = [
  row("CY-LATE", { expected_end: daysFromToday(-21), source: "cutback", overdue_days: 21, level: "overdue" }),
  row("CY-SOON", { expected_end: daysFromToday(5), source: "weeks_in_ground", level: "due_soon" }),
  row("CY-FINE", { expected_end: daysFromToday(90), source: "harvest_end" }),
  row("CY-NONE", { missing: true, variety: "Hass V", protocol: "Hass P" }),
];

beforeEach(() => {
  vi.mocked(api.listCycles).mockReset().mockResolvedValue({ cycles });
  vi.mocked(api.listUnits).mockReset().mockResolvedValue({ units: [] });
  expiryRows.mockReset().mockReturnValue(ROWS);
});

describe("expiry wording", () => {
  it("names what ends the cycle and how long ago", () => {
    const today = new Date(2026, 11, 10);
    expect(expiryLabel(row("x", { expected_end: "2026-11-19", source: "cutback", level: "overdue", overdue_days: 21 }), today))
      .toBe("Overdue · cutback due 19 Nov (3 weeks ago)");
    expect(expiryLabel(row("x", { expected_end: "2026-12-15", source: "weeks_in_ground", level: "due_soon" }), today))
      .toBe("Due soon · uprooting due 15 Dec (in 5 days)");
    expect(expiryLabel(row("x", { expected_end: "2025-12-10", source: "lifespan", level: "overdue" }), today))
      .toBe("Overdue · end of life 10 Dec 2025 (12 months ago)");
    expect(expiryLabel(row("x", { expected_end: "2027-03-01", source: "harvest_end" }), today)).toBeNull();
  });
});

describe("Cycles page expiry", () => {
  it("badges overdue and due-soon cycles, hints at a missing length, and the card filters to the overdue", async () => {
    renderPage(<Cycles />);
    await screen.findByTestId("gantt-CY-LATE");
    await waitFor(() => expect(screen.getByTestId("expiry-badge-CY-LATE")).toBeInTheDocument());
    expect(screen.getByTestId("expiry-badge-CY-LATE")).toHaveAttribute("data-level", "overdue");
    expect(screen.getByTestId("expiry-badge-CY-LATE")).toHaveTextContent(/^Overdue · cutback due .* \(3 weeks ago\)$/);
    expect(screen.getByTestId("expiry-badge-CY-SOON")).toHaveTextContent(/^Due soon · uprooting due .* \(in 5 days\)$/);
    expect(screen.queryByTestId("expiry-badge-CY-FINE")).toBeNull();
    const hint = screen.getByTestId("expiry-missing-CY-NONE");
    expect(hint).toHaveTextContent("No cycle length set");
    expect(screen.getByRole("link", { name: "variety" })).toHaveAttribute("href", "/app/production-variety/Hass%20V");
    expect(screen.getByRole("link", { name: "protocol" })).toHaveAttribute("href", "/app/production-protocol/Hass%20P");
    expect(screen.getByTestId("gantt-overdue-CY-LATE")).toBeInTheDocument();

    const card = screen.getByTestId("overdue-card");
    expect(card).toHaveTextContent("Overdue cycles");
    expect(card).toHaveTextContent("1");
    fireEvent.click(card);
    expect(card).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("gantt-CY-LATE")).toBeInTheDocument();
    expect(screen.queryByTestId("gantt-CY-SOON")).toBeNull();
    expect(screen.queryByTestId("gantt-CY-NONE")).toBeNull();
    fireEvent.click(card);
    expect(screen.getByTestId("gantt-CY-SOON")).toBeInTheDocument();
  });

  it("shows the badges in the list too", async () => {
    renderPage(<Cycles />);
    await screen.findByTestId("gantt-CY-LATE");
    fireEvent.mouseDown(screen.getByRole("tab", { name: "List" }));
    await waitFor(() => expect(screen.getAllByTestId("expiry-badge-CY-LATE").length).toBeGreaterThan(0));
  });
});

describe("CycleGantt overdue stretch", () => {
  it("hatches from the expected end to today, only for an overdue cycle", () => {
    const expiry = new Map(ROWS.map((r) => [r.cycle, r]));
    render(<CycleGantt cycles={cycles} accent="#2a7" unitLabel="Block" expiry={expiry} />);
    const late = screen.getByTestId("gantt-overdue-CY-LATE");
    expect(late.style.background).toContain("repeating-linear-gradient");
    expect(late.style.background).toContain("var(--sd-expiry-overdue)");
    expect(parseFloat(late.style.width)).toBeGreaterThan(0);
    expect(late).toHaveAttribute("title", expect.stringMatching(/^Overdue · cutback due/));
    expect(screen.queryByTestId("gantt-overdue-CY-SOON")).toBeNull();
    expect(screen.queryByTestId("gantt-overdue-CY-FINE")).toBeNull();
    expect(screen.getByText("Past its expected end")).toBeInTheDocument();
  });
});
