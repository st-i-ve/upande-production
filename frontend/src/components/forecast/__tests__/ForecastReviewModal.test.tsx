import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/forecast-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/forecast-api")>()),
  forecastReview: vi.fn(),
  saveForecastWeeks: vi.fn(),
  setForecastLock: vi.fn(),
}));
import { ToastProvider } from "@/components/Toast";
import { ForecastReviewModal, effective } from "@/components/forecast/ForecastReviewModal";
import * as api from "@/lib/forecast-api";
import type { ReviewForecast } from "@/lib/forecast-api";

const fc = (over: Partial<ReviewForecast> = {}): ReviewForecast => ({
  name: "FC-1",
  unit: "Test Block 1",
  farm: "Test Farm",
  field_crop: "Test Veg",
  cycle: "CYC-1",
  season: 2027,
  source: "Model",
  method: "Per hectare",
  uom: "Kg",
  locked: 0,
  basis: "2 ha x 20000 per ha",
  generated_on: "2026-12-07 05:00:00",
  total_expected: 40000,
  weeks: [
    { week_start: "2027-03-01", iso_week: 9, generated_qty: 20000, overridden: 0, override_qty: 0, note: "", expected_qty: 20000 },
    { week_start: "2027-03-08", iso_week: 10, generated_qty: 20000, overridden: 0, override_qty: 0, note: "", expected_qty: 20000 },
  ],
  ...over,
});

const wrap = (props: Partial<Parameters<typeof ForecastReviewModal>[0]> = {}) =>
  render(
    <ToastProvider>
      <ForecastReviewModal crop="Test Section" farm="Test Farm" farms={["Test Farm", "Other Farm"]} blocks={[{ unit: "Test Block 1", farm: "Test Farm" }]} onClose={() => {}} {...props} />
    </ToastProvider>,
  );

describe("ForecastReviewModal", () => {
  beforeEach(() => {
    vi.mocked(api.forecastReview).mockReset().mockResolvedValue({ forecasts: [fc()], can_edit: true });
    vi.mocked(api.saveForecastWeeks).mockReset().mockResolvedValue({ name: "FC-1", total_expected: 35000, weeks: fc().weeks });
    vi.mocked(api.setForecastLock).mockReset().mockResolvedValue({ name: "FC-1", locked: 1 });
  });

  it("loads with the page's farm and block filters", async () => {
    wrap({ block: "Test Block 1" });
    expect(await screen.findByRole("table", { name: "Forecast weeks" })).toBeInTheDocument();
    expect(api.forecastReview).toHaveBeenCalledWith("Test Section", "Test Farm", "Test Block 1");
    expect(screen.getByText("2 ha x 20000 per ha")).toBeInTheDocument();
  });

  it("overrides a week with a note and saves the effective figure", async () => {
    wrap();
    fireEvent.click(await screen.findByRole("checkbox", { name: "Override 2027-03-01" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Override quantity 2027-03-01" }), { target: { value: "15000" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Note 2027-03-01" }), { target: { value: "hail" } });
    expect(screen.getByTestId("review-total")).toHaveTextContent("35,000");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.saveForecastWeeks).toHaveBeenCalled());
    const [name, weeks] = vi.mocked(api.saveForecastWeeks).mock.calls[0];
    expect(name).toBe("FC-1");
    expect(weeks[0]).toEqual({ week_start: "2027-03-01", overridden: 1, override_qty: 15000, note: "hail" });
    expect(weeks[1]).toMatchObject({ overridden: 0 });
  });

  it("locks and unlocks", async () => {
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: /Lock/ }));
    await waitFor(() => expect(api.setForecastLock).toHaveBeenCalledWith("FC-1", true));
    vi.mocked(api.forecastReview).mockResolvedValue({ forecasts: [fc({ locked: 1 })], can_edit: true });
    fireEvent.click(await screen.findByRole("button", { name: /Lock/ }));
    expect(await screen.findByRole("button", { name: /Unlock/ })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Override 2027-03-01" })).toBeDisabled(); // a locked forecast is read-only
  });

  it("is read-only without edit rights and says when there is nothing", async () => {
    vi.mocked(api.forecastReview).mockResolvedValue({ forecasts: [fc()], can_edit: false });
    wrap();
    expect(await screen.findByRole("checkbox", { name: "Override 2027-03-01" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    vi.mocked(api.forecastReview).mockResolvedValue({ forecasts: [], can_edit: true });
  });

  it("counts a week as the override when set, else the generated figure", () => {
    const w = { overridden: 0 as const, override_qty: 0, generated_qty: 10, expected_qty: 7 };
    expect(effective(w, "Model")).toBe(10);
    expect(effective(w, "Manual")).toBe(7);
    expect(effective({ ...w, overridden: 1, override_qty: 3 }, "Model")).toBe(3);
  });
});
