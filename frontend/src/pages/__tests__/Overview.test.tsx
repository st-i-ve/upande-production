import "@testing-library/jest-dom/vitest";
import { screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Overview } from "@/pages/Overview";
import * as api from "@/lib/api";
import { NO_CYCLES, renderPage } from "./testkit";

vi.mock("@/lib/api", async (orig) => ({ ...(await orig<typeof api>()), getOverview: vi.fn(), cycleFlags: vi.fn() }));
vi.mock("@/lib/overview-api", () => ({ getOverviewExtras: vi.fn().mockResolvedValue({ error: "no extras" }) }));
import * as oapi from "@/lib/overview-api";
const getOverview = vi.mocked(api.getOverview);

const tiles = {
  active_cycles: 7,
  tasks_total: 40,
  tasks_done: 30,
  done_pct: 75,
  deviations: 3,
  person_days_mtd: 1234,
  forecast_next4: 52000,
  committed_next4: 18000,
  harvest_qty_season: 910000,
};

describe("Overview", () => {
  beforeEach(() => {
    getOverview.mockReset();
    vi.mocked(api.cycleFlags).mockReset().mockResolvedValue({ error: "no" });
  });

  it("says so when the crop has no units", async () => {
    getOverview.mockResolvedValue({ tiles: { ...tiles, active_cycles: 0 }, blocks: [] });
    renderPage(<Overview />);
    expect(await screen.findByText(/No orchard blocks recorded for Avocado yet/i)).toBeTruthy();
  });

  it("shows the key figures and a block row, with money formatted", async () => {
    getOverview.mockResolvedValue({
      tiles,
      blocks: [
        {
          unit: "Block A1",
          unit_type: "Orchard Block",
          parent: "Farm 1",
          area_ha: 12.34,
          cycle: "CYC-2026-0001",
          item: "Hass",
          tasks_open: 4,
          person_days_season: 987,
          harvest_qty_season: 5000,
        },
      ],
    });
    renderPage(<Overview />);
    expect(await screen.findByText("1,234")).toBeTruthy();
    expect(screen.getByText("Person-days this month")).toBeTruthy();
    expect(screen.getByText(/910,000/)).toBeTruthy();
    expect(screen.getByText("Block A1")).toBeTruthy();
    expect(screen.getByText("12.3")).toBeTruthy();
    expect(screen.getByText("987")).toBeTruthy();
    expect(screen.queryByText(/KES/)).toBeNull();
  });

  it("shows a section with crops harvest by crop and never one mixed total", async () => {
    const FV = { ...NO_CYCLES, name: "Fruits & Vegetables", crop_key: "fruits-vegetables", uses_crop_cycles: 1, unit_label: "Block", has_field_crops: 1, field_crops: [] };
    getOverview.mockResolvedValue({
      tiles,
      blocks: [{ unit: "P1-B3", unit_type: "Pivot Block", parent: "P1", area_ha: 2, cycle: "CYC-1", item: "Cabbage - Gloria F1", field_crop: "Cabbage", variety: "Gloria F1", tasks_open: 1, person_days_season: 0, harvest_qty_season: 1200 }],
      harvest_by_crop: [
        { field_crop: "Cabbage", uom: "Pieces", qty: 1200, value: 0 },
        { field_crop: "Potato", uom: "Kg", qty: 3400, value: 0 },
      ],
      field_crops: { Cabbage: { uom: "Pieces", color: null }, Potato: { uom: "Kg", color: null } },
    });
    renderPage(<Overview />, true, FV);
    const list = await screen.findByTestId("harvest-by-crop");
    expect(list).toHaveTextContent("Cabbage");
    expect(list).toHaveTextContent("1,200 Pieces");
    expect(list).toHaveTextContent("3,400 Kg");
    expect(screen.getAllByText("Cabbage (Gloria F1)").length).toBeGreaterThan(0);
    expect(screen.queryByText(/910,000/)).toBeNull();
  });

  it("keeps the single-crop layout for a section whose one crop is listed (Avocado)", async () => {
    const AV = { ...NO_CYCLES, name: "Avocado", crop_key: "avocado", uses_crop_cycles: 1, has_field_crops: 0, field_crops: [{ name: "Avocado", crop_name: "Avocado", harvest_uom: "Kg" }] };
    getOverview.mockResolvedValue({
      tiles,
      blocks: [{ unit: "B1", unit_type: "Block", parent: "P1", area_ha: 2, cycle: "CYC-1", item: "Avocado - Hass", field_crop: "Avocado", variety: "Hass", tasks_open: 1, person_days_season: 0, harvest_qty_season: 1200 }],
      harvest_by_crop: [{ field_crop: "Avocado", uom: "Kg", qty: 1200, value: 0 }],
      field_crops: { Avocado: { uom: "Kg", color: null } },
    });
    renderPage(<Overview />, true, AV as never);
    await waitFor(() => expect(getOverview).toHaveBeenCalled());
    expect(await screen.findByText("current calendar year")).toBeInTheDocument();
    expect(screen.queryByTestId("harvest-by-crop")).toBeNull();
    expect(screen.queryByText("current calendar year, by crop")).toBeNull();
  });

  it("counts pending approvals as submissions and links to the Approvals page", async () => {
    getOverview.mockResolvedValue({ tiles, blocks: [] });
    vi.mocked(oapi.getOverviewExtras).mockResolvedValue({
      trend: [], forecast_weeks: [], operations: [], upcoming: [], recent_deviations: [], blocks: [], pending_approvals: 4,
    } as never);
    renderPage(<Overview />);
    const hint = await screen.findByText("submissions waiting for a manager");
    expect(hint.closest("a")?.getAttribute("href")).toBe("#/avocado/approvals");
    expect(screen.queryByText(/entries waiting/i)).toBeNull();
  });

  it("shows person-days, not labour cost, even without pay access", async () => {
    getOverview.mockResolvedValue({ tiles, blocks: [] });
    renderPage(<Overview />, false);
    await waitFor(() => expect(getOverview).toHaveBeenCalled());
    await screen.findByText(/No orchard blocks/i);
    expect(screen.queryByText(/Labour this month/i)).toBeNull();
    expect(screen.getByText("Person-days this month")).toBeTruthy();
  });

  it("toasts the server's error text unchanged", async () => {
    getOverview.mockResolvedValue({ error: "You may not see this crop." });
    renderPage(<Overview />);
    expect(await screen.findByText("You may not see this crop.")).toBeTruthy();
  });

  it("shows no cycle or stage columns for a crop without cycles", async () => {
    getOverview.mockResolvedValue({
      tiles,
      blocks: [
        { unit: "Bed 1", unit_type: "Bed", parent: null, area_ha: 0.1, cycle: null, item: null, tasks_open: 2, person_days_season: 0, harvest_qty_season: 10 },
      ],
    });
    renderPage(<Overview />, true, NO_CYCLES);
    expect(await screen.findByText("Bed 1")).toBeTruthy();
    expect(screen.queryByText("Cycle")).toBeNull();
    expect(screen.queryByText("Stage")).toBeNull();
    expect(screen.queryByText(/No active cycle/i)).toBeNull();
    expect(screen.queryByText(/active cycles/i)).toBeNull();
  });

  it("lists cycles that are off protocol", async () => {
    getOverview.mockResolvedValue({ tiles, blocks: [] });
    vi.mocked(api.cycleFlags).mockResolvedValue({
      rows: [{ cycle: "CYC-9", unit: "Block A", variety: "Hass", flags: ["Block A flowered 3 weeks late"] }],
    });
    renderPage(<Overview />);
    const card = await screen.findByTestId("off-protocol");
    expect(card).toHaveTextContent("Block A flowered 3 weeks late");
    expect(screen.getByText("Off protocol")).toBeTruthy();
  });

  it("says every cycle is on protocol when nothing is flagged", async () => {
    getOverview.mockResolvedValue({ tiles, blocks: [] });
    vi.mocked(api.cycleFlags).mockResolvedValue({ rows: [] });
    renderPage(<Overview />);
    expect(await screen.findByText("Every cycle is on protocol.")).toBeTruthy();
  });

  it("rolls harvest up per crop category without adding Kg to Pieces", async () => {
    const FV = {
      ...NO_CYCLES, name: "Fruits & Vegetables", crop_key: "fruits-vegetables", uses_crop_cycles: 1, unit_label: "Block", has_field_crops: 1,
      field_crops: [
        { name: "Cabbage", crop_name: "Cabbage", crop_group: "Vegetable Crops", harvest_uom: "Pieces", product: null, color: null, enabled: 1 },
        { name: "Potato", crop_name: "Potato", crop_group: "Vegetable Crops", harvest_uom: "Kg", product: null, color: null, enabled: 1 },
        { name: "Onion", crop_name: "Onion", crop_group: "Vegetable Crops", harvest_uom: "Kg", product: null, color: null, enabled: 1 },
      ],
    };
    getOverview.mockResolvedValue({
      tiles,
      blocks: [],
      harvest_by_crop: [
        { field_crop: "Cabbage", uom: "Pieces", qty: 1200, value: 0 },
        { field_crop: "Potato", uom: "Kg", qty: 3400, value: 0 },
        { field_crop: "Onion", uom: "Kg", qty: 600, value: 0 },
      ],
      field_crops: {},
    } as never);
    renderPage(<Overview />, true, FV as never);
    await screen.findByTestId("harvest-by-crop");
    const lines = screen.getAllByTestId("group-rollup").map((l) => l.textContent);
    expect(lines).toHaveLength(2);
    expect(lines.some((l) => /Vegetable Crops.*4,000 Kg/.test(l ?? ""))).toBe(true);
    expect(lines.some((l) => /Vegetable Crops.*1,200 Pieces/.test(l ?? ""))).toBe(true);
  });
});
