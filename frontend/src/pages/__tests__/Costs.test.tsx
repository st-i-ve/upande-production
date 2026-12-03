import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderPage } from "./helpers";

vi.mock("@/lib/api", () => ({ blockCosts: vi.fn() }));
vi.mock("@/lib/blockcost-api", () => ({ blockBreakdown: vi.fn() }));
vi.mock("@/lib/insights-api", () => ({ costTrend: vi.fn() }));
import { blockCosts } from "@/lib/api";
import { blockBreakdown } from "@/lib/blockcost-api";
import { costTrend } from "@/lib/insights-api";
import { Costs } from "@/pages/Costs";

const mocked = vi.mocked(blockCosts);
const base = { unit_type: "Pivot Block", is_group: 0, area_ha: 2, harvest_qty: 100, cost_per_ha: 0 };

describe("Costs", () => {
  beforeEach(() => {
    mocked.mockReset();
    vi.mocked(costTrend).mockReset().mockResolvedValue({ weeks: [] });
  });

  it("shows an empty state", async () => {
    mocked.mockResolvedValue({ rows: [] });
    renderPage(<Costs />);
    expect(await screen.findByText(/No block costs for this period/i)).toBeInTheDocument();
  });

  it("rolls a group up, expands to blocks, and paints a negative margin red", async () => {
    mocked.mockResolvedValue({
      rows: [
        { ...base, unit: "Pivot 1", parent: null, is_group: 1, area_ha: 5, person_days: 120, inputs: 2000000, total_cost: 2000000, cost_per_ha: 400000, harvest_qty: 300, revenue: 1000000, margin: -1000000 },
        { ...base, unit: "Block A", parent: "Pivot 1", person_days: 80, inputs: 1100000, total_cost: 1100000, revenue: 1200000, margin: 100000 },
        { ...base, unit: "Block B", parent: "Pivot 1", person_days: 40, inputs: 900000, total_cost: 900000, revenue: 0, margin: -900000 },
      ],
    } as never);
    renderPage(<Costs />);
    const group = await screen.findByTestId("cost-row-Pivot 1");
    expect(group).toHaveTextContent("KES 2,000,000");
    expect(screen.getByTestId("margin-Pivot 1").className).toMatch(/sev-critical/);
    expect(screen.queryByTestId("cost-row-Block B")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Expand Pivot 1/ }));
    expect(screen.getByTestId("cost-row-Block B")).toBeInTheDocument();
    expect(screen.getByTestId("margin-Block B").className).toMatch(/sev-critical/);
    expect(screen.getByTestId("margin-Block A").className).not.toMatch(/sev-critical/);
    // chart draws leaf blocks only, the loss in red
    expect(screen.getByTestId("bar-Block B")).toHaveAttribute("data-negative", "true");
    expect(screen.queryByTestId("bar-Pivot 1")).toBeNull();
  });

  it("hides money when pay is not visible", async () => {
    mocked.mockResolvedValue({
      rows: [{ ...base, unit: "Block A", parent: null, person_days: 7, inputs: 10, total_cost: 10, cost_per_ha: 5, revenue: 5, margin: -5 }],
    } as never);
    renderPage(<Costs />, { can_see_pay: false });
    await waitFor(() => expect(screen.getByTestId("cost-row-Block A")).toBeInTheDocument());
    expect(screen.getByText(/Money figures are hidden/i)).toBeInTheDocument();
    expect(screen.queryByText("Labour")).toBeNull();
    expect(screen.getAllByText("Person-days").length).toBeGreaterThan(0);
    expect(screen.queryByText(/KES/)).toBeNull();
  });

  it("breakdown lists inputs per ha", async () => {
    mocked.mockResolvedValue({ rows: [{ ...base, unit: "Block A", parent: null, person_days: 6, inputs: 50, total_cost: 50, revenue: 0, margin: -50 }] } as never);
    vi.mocked(blockBreakdown).mockReset().mockResolvedValue({
      unit: "Block A",
      area_ha: 2,
      labour: [{ operation: "OP-0007", operation_name: "Pruning", qty_by_uom: [{ uom: "Tree", qty: 40 }], workers: 3, person_days: 6 }],
      inputs: [{ item_code: "NPK", item_name: "NPK 17", item_group: "Fertiliser", qty: 100, uom: "Kg", amount: 50, per_ha: 50, planned_qty: 120 }],
      other: [{ account: "Repairs - MUT", amount: 20 }],
      totals: { person_days: 6, inputs: 50, other: 20, total: 70, per_ha: 35 },
      budget: { erp_budget: 50, actual_this_fy: 70 },
    } as never);
    renderPage(<Costs />);
    fireEvent.click(await screen.findByRole("button", { name: /cost breakdown for Block A/i }));
    const row = await screen.findByTestId("input-NPK");
    expect(row).toHaveTextContent("NPK 17");
    expect(row).toHaveTextContent("100.00 Kg");
    expect(screen.getByTestId("per-ha-NPK")).toHaveTextContent("50.00 Kg/ha");
    expect(row).toHaveTextContent("120.00 Kg");
    expect(screen.getByTestId("breakdown-labour")).toHaveTextContent("Pruning");
    expect(screen.getByTestId("breakdown-labour")).not.toHaveTextContent("OP-0007");
    expect(screen.getByTestId("breakdown-other")).toHaveTextContent("Repairs - MUT");
    expect(screen.getByTestId("breakdown-totals")).toHaveTextContent("KES 70");
    expect(screen.getByTestId("breakdown-totals")).not.toHaveTextContent("Labour");
    expect(screen.getByText(/over budget/i)).toBeInTheDocument();
    expect(blockBreakdown).toHaveBeenCalledWith("Block A", expect.any(String), expect.any(String));
    expect(screen.queryByText("Paid by WM")).toBeNull(); // no WM payment figures sent: no column
  });

  it("shows what Work Management paid next to person-days", async () => {
    mocked.mockResolvedValue({
      rows: [{ ...base, unit: "Block A", parent: null, person_days: 6, labour_paid: 1920, inputs: 50, total_cost: 1970, revenue: 0, margin: -1970 }],
    } as never);
    vi.mocked(blockBreakdown).mockReset().mockResolvedValue({
      unit: "Block A",
      area_ha: 2,
      labour: [{ operation: "OP-0007", operation_name: "Pruning", qty_by_uom: [{ uom: "Tree", qty: 40 }], workers: 3, person_days: 6, paid: 1920 }],
      inputs: [],
      other: [],
      totals: { person_days: 6, labour_paid: 1920, inputs: 50, other: 0, total: 1970, per_ha: 985 },
      budget: { erp_budget: null, actual_this_fy: 1970 },
    } as never);
    renderPage(<Costs />);
    expect(await screen.findByTestId("paid-Block A")).toHaveTextContent("KES 1,920");
    expect(screen.getAllByText("Paid by WM").length).toBeGreaterThan(0);
    expect(screen.getByText("Labour paid")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /cost breakdown for Block A/i }));
    const labour = await screen.findByTestId("breakdown-labour");
    expect(labour).toHaveTextContent("KES 1,920");
    expect(screen.getByTestId("breakdown-totals")).toHaveTextContent("Labour paid by Work Management");
    expect(screen.getByTestId("breakdown-totals")).toHaveTextContent("KES 1,970");
  });

  it("never shows WM pay to a viewer without pay visibility", async () => {
    mocked.mockResolvedValue({
      rows: [{ ...base, unit: "Block A", parent: null, person_days: 6, labour_paid: null, inputs: 50, total_cost: 50, revenue: 0, margin: -50 }],
    } as never);
    renderPage(<Costs />, { can_see_pay: false });
    await waitFor(() => expect(screen.getByTestId("cost-row-Block A")).toBeInTheDocument());
    expect(screen.queryByText("Paid by WM")).toBeNull();
    expect(screen.queryByText("Labour paid")).toBeNull();
  });
});
