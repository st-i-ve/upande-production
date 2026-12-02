import "@testing-library/jest-dom/vitest";
import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { SectionCrop } from "@/lib/properties";

// The crop switcher, as the section's pages read it.
const scope = vi.hoisted(() => ({ fieldCrop: null as string | null, crops: [] as SectionCrop[] }));
vi.mock("@/lib/crop-scope", () => ({
  SCOPE_KEY: "fc",
  useCropScope: () => ({
    fieldCrop: scope.fieldCrop,
    crops: scope.crops,
    current: scope.crops.find((c) => c.name === scope.fieldCrop) ?? null,
    setFieldCrop: vi.fn(),
  }),
}));
vi.mock("@/lib/api", async (orig) => ({
  ...(await orig<typeof import("@/lib/api")>()),
  getOverview: vi.fn(),
  cycleFlags: vi.fn(),
  listCycles: vi.fn(),
  listUnits: vi.fn(),
  listProtocols: vi.fn(),
  forecastSummary: vi.fn(),
  listSamples: vi.fn(),
  listCommitments: vi.fn(),
}));
vi.mock("@/lib/overview-api", () => ({ getOverviewExtras: vi.fn().mockResolvedValue({ error: "no extras" }) }));
vi.mock("@/lib/varieties-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/varieties-api")>()),
  listVarieties: vi.fn().mockResolvedValue({ varieties: [] }),
  listRules: vi.fn().mockResolvedValue({ rules: [] }),
}));

import * as api from "@/lib/api";
import { Cycles } from "@/pages/Cycles";
import { Forecast } from "@/pages/Forecast";
import { Overview } from "@/pages/Overview";
import { BANDS } from "./bands-fixtures";
import { CROP, renderPage } from "./testkit";

const crop = (name: string): SectionCrop => ({ name, crop_name: name, properties: { uses_crop_cycles: 1 }, sub_crops: [] });
const X = "Test Crop X";
const Y = "Test Crop Y";
const SECTION = {
  ...CROP,
  name: "Test Section A",
  crop_key: "test-section-a",
  unit_label: "Block",
  has_field_crops: 1,
  field_crops: [
    { name: X, crop_name: X, harvest_uom: "Kg", product: null, color: null, enabled: 1 as const },
    { name: Y, crop_name: Y, harvest_uom: "Pieces", product: null, color: null, enabled: 1 as const },
  ],
  section_crops: [crop(X), crop(Y)],
};

const tiles = { active_cycles: 2, tasks_total: 4, tasks_done: 2, done_pct: 50, deviations: 0, labour_cost_mtd: 0, forecast_next4: 0, committed_next4: 0, harvest_qty_season: 0 };
const block = (unit: string, field_crop: string | null) => ({
  unit, unit_type: "Block", parent: null, area_ha: 1, cycle: `CYC-${unit}`, item: null, field_crop, variety: null, tasks_open: 0, labour_cost_season: 0, harvest_qty_season: 10,
});
const cycle = (name: string, field_crop: string | null) => ({
  name, title: name, unit: `U-${name}`, item: null, field_crop, cycle_type: "Season", start_date: "2026-02-01", expected_harvest_start: null,
  expected_harvest_end: null, protocol: null, status: "Active", area_ha: 1, previous_cycle: null,
});
const unitRow = (name: string, field_crop: string | null) => ({
  name, unit_type: "Block", parent: null, is_group: 0 as const, area_ha: 1, plant_count: 0, cost_center: null, status: "Active",
  current_cycle: `CYC-${name}`, item: null, has_geojson: 0 as const, field_crop, cycles: [],
});

beforeEach(() => {
  scope.fieldCrop = null;
  scope.crops = SECTION.section_crops;
  vi.mocked(api.cycleFlags).mockReset().mockResolvedValue({ error: "no" });
  vi.mocked(api.listProtocols).mockReset().mockResolvedValue({ rows: [] });
  vi.mocked(api.listSamples).mockReset().mockResolvedValue({ rows: [] });
  vi.mocked(api.listCommitments).mockReset().mockResolvedValue({ rows: [] });
  vi.mocked(api.getOverview).mockReset().mockResolvedValue({
    tiles,
    blocks: [block("B-X", X), block("B-Y", Y), block("B-EMPTY", null)],
    harvest_by_crop: [
      { field_crop: X, uom: "Kg", qty: 1200, value: 0 },
      { field_crop: Y, uom: "Pieces", qty: 3400, value: 0 },
    ],
    field_crops: { [X]: { uom: "Kg", color: null }, [Y]: { uom: "Pieces", color: null } },
  });
  vi.mocked(api.listCycles).mockReset().mockResolvedValue({ cycles: [cycle("CYC-X", X), cycle("CYC-Y", Y), cycle("CYC-NONE", null)] } as never);
  vi.mocked(api.listUnits).mockReset().mockResolvedValue({ units: [unitRow("B-X", X), unitRow("B-Y", Y)] } as never);
  vi.mocked(api.forecastSummary).mockReset().mockResolvedValue({
    uom: "Kg", weeks: [], seasons: [], bands: BANDS,
    units: [
      { unit: "B-X", forecast: 100, forecast_to_date: 50, actual: 40, error_pct: -20 },
      { unit: "B-Y", forecast: 200, forecast_to_date: 80, actual: 90, error_pct: 12.5 },
    ],
    totals: { forecast: 300, forecast_to_date: 130, actual: 130, committed: 0, error_pct: 0 },
    by_crop: [
      { field_crop: X, uom: "Kg", forecast: 100, forecast_to_date: 50, actual: 40, committed: 0, error_pct: -20 },
      { field_crop: Y, uom: "Pieces", forecast: 200, forecast_to_date: 80, actual: 90, committed: 0, error_pct: 12.5 },
    ],
  });
});

describe("Overview under the crop switcher", () => {
  it("shows every crop's harvest and block for All", async () => {
    renderPage(<Overview />, true, SECTION);
    const list = await screen.findByTestId("harvest-by-crop");
    expect(list).toHaveTextContent(X);
    expect(list).toHaveTextContent(Y);
    expect(screen.getByText("B-X")).toBeInTheDocument();
    expect(screen.getByText("B-Y")).toBeInTheDocument();
    expect(screen.getByText("B-EMPTY")).toBeInTheDocument();
  });

  it("shows only the scoped crop's harvest and blocks", async () => {
    scope.fieldCrop = X;
    renderPage(<Overview />, true, SECTION);
    const list = await screen.findByTestId("harvest-by-crop");
    expect(list).toHaveTextContent(X);
    expect(list).not.toHaveTextContent(Y);
    expect(screen.getByText("B-X")).toBeInTheDocument();
    expect(screen.queryByText("B-Y")).toBeNull();
    expect(screen.queryByText("B-EMPTY")).toBeNull();
  });
});

describe("Cycles under the crop switcher", () => {
  it("shows every cycle for All, and hides its own Crop filter while the switcher shows", async () => {
    renderPage(<Cycles />, true, SECTION);
    expect(await screen.findByTestId("gantt-CYC-X")).toBeInTheDocument();
    expect(screen.getByTestId("gantt-CYC-Y")).toBeInTheDocument();
    expect(screen.getByTestId("gantt-CYC-NONE")).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: /^Crop/ })).toBeNull();
  });

  it("shows only the scoped crop's cycles", async () => {
    scope.fieldCrop = Y;
    renderPage(<Cycles />, true, SECTION);
    expect(await screen.findByTestId("gantt-CYC-Y")).toBeInTheDocument();
    expect(screen.queryByTestId("gantt-CYC-X")).toBeNull();
    expect(screen.queryByTestId("gantt-CYC-NONE")).toBeNull();
  });

  it("keeps its own Crop filter in a section with one crop (no switcher)", async () => {
    scope.crops = [crop(X)];
    renderPage(<Cycles />, true, SECTION);
    await screen.findByTestId("gantt-CYC-X");
    expect(screen.getByTestId("gantt-CYC-Y")).toBeInTheDocument();
    expect(screen.getAllByText("All crops").length).toBeGreaterThan(0);
  });
});

describe("Forecast under the crop switcher", () => {
  it("lists every crop's line for All", async () => {
    renderPage(<Forecast />, true, SECTION);
    const t = await screen.findByTestId("forecast-by-crop");
    expect(t).toHaveTextContent(X);
    expect(t).toHaveTextContent(Y);
  });

  it("lists only the scoped crop's line and blocks", async () => {
    scope.fieldCrop = X;
    renderPage(<Forecast />, true, SECTION);
    const t = await screen.findByTestId("forecast-by-crop");
    expect(t).toHaveTextContent(X);
    expect(t).not.toHaveTextContent(Y);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Accuracy" }));
    const table = await screen.findByRole("table");
    expect(await within(table).findByText("B-X")).toBeInTheDocument();
    expect(within(table).queryByText("B-Y")).toBeNull();
  });
});
