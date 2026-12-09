import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SeasonDiscrepancyCard, SeasonTotalsTable, seasonState } from "@/components/forecast/SeasonTotals";
import * as api from "@/lib/api";

vi.mock("@/lib/api", async (orig) => ({ ...(await orig<typeof api>()), seasonDiscrepancies: vi.fn() }));

const row = (over: Partial<api.SeasonTotalRow>): api.SeasonTotalRow => ({
  unit: "Avocado Block B", unit_name: "Avocado Block B", crop: "Avocado", farm: "Mutara", status: "Retired",
  year: 2026, season_part: "Early", season: "2026 early crop", typed_kg: 59300,
  typed_sources: [{ source: "Old yield history", record: "B-2026-Early", kg: 59300 }],
  picks_kg: 68300, picks: 9, mis_keyed_kg: 9000, used_kg: 68300, used_basis: "picks",
  diff_kg: 9000, diff_pct: 15.2, flagged: true, ...over,
});

const typedOnly = row({ unit: "PH1-AV1B2", unit_name: "PH1-AV1B2", status: "Active", season: "2026 whole year", season_part: "Year",
  typed_kg: 33334.5, typed_sources: [{ source: "Cycle setup", record: "CYC-1", kg: 33334.5 }], picks_kg: 0, picks: 0, mis_keyed_kg: 0,
  used_kg: 33334.5, used_basis: "typed", diff_kg: null, diff_pct: null, flagged: false });

describe("season totals", () => {
  it("names the state of a row", () => {
    expect(seasonState(row({}))).toEqual({ label: "Differs", kind: "warn" });
    expect(seasonState(row({ flagged: false, diff_kg: 0, diff_pct: 0 }))).toEqual({ label: "Matches", kind: "good" });
    expect(seasonState(typedOnly)).toEqual({ label: "Typed only", kind: "" });
  });

  it("shows typed, picks and the difference side by side", () => {
    render(<SeasonTotalsTable rows={[row({})]} showUnit />);
    const r = within(screen.getByTestId("season-totals-table")).getAllByRole("row")[1];
    expect(r).toHaveTextContent("Avocado Block B");
    expect(r).toHaveTextContent("59.3 t");
    expect(r).toHaveTextContent("68.3 t");
    expect(r).toHaveTextContent("+9.0 t");
    expect(r).toHaveTextContent("+15.2%");
    expect(r).toHaveTextContent("9.0 t keyed as several days");
    expect(r).toHaveTextContent("Differs");
  });

  it("lists compared seasons, typed-only ones behind a toggle", async () => {
    vi.mocked(api.seasonDiscrepancies).mockResolvedValue({ tolerance_pct: 2, flagged: 1, typed_only: 1, rows: [row({}), typedOnly] });
    render(<SeasonDiscrepancyCard crop="Avocado" />);
    expect(await screen.findByText("1 differ")).toBeInTheDocument();
    expect(screen.getByText("Avocado Block B")).toBeInTheDocument();
    expect(screen.queryByText("PH1-AV1B2")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Typed only \(1\)/ }));
    expect(screen.getByText("PH1-AV1B2")).toBeInTheDocument();
    expect(api.seasonDiscrepancies).toHaveBeenCalledWith("Avocado", undefined);
  });
});
