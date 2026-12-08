import "@testing-library/jest-dom/vitest";
import { screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BedsOverview } from "@/pages/beds/BedsOverview";
import { Harvesting } from "@/pages/beds/BedLists";
import { BedUnits } from "@/pages/beds/BedUnits";
import * as flowers from "@/lib/beds-api";
import { isBedsSection } from "@/lib/crops";
import { navForCrop, viewAllowed } from "@/lib/nav";
import { CROP, renderPage } from "./testkit";

vi.mock("@/lib/beds-api", async (orig) => ({
  ...(await orig<typeof flowers>()),
  getList: vi.fn(),
  bedsData: vi.fn(),
  itemNames: vi.fn(),
}));

const ROSES = {
  ...CROP, name: "Standard Roses", crop_key: "standard-roses", unit_label: "Greenhouse", sub_unit_label: "Bed",
  desk_launcher: "Crop Production desk",
  properties: { uses_crop_cycles: 1 as const, has_cut_stages: 1 as const },
};

describe("beds sections", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // recharts' ResponsiveContainer measures with a ResizeObserver, which jsdom lacks
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  });

  it("is read from desk_launcher, falling back to the Greenhouse unit", () => {
    expect(isBedsSection(ROSES)).toBe(true);
    expect(isBedsSection({ unit_label: "Greenhouse" })).toBe(true);
    expect(isBedsSection({ unit_label: "Block", desk_launcher: "Production App" })).toBe(false);
    expect(isBedsSection(CROP)).toBe(false);
  });

  it("gives beds sections their own screens and the shared views, and the others none of the beds-only ones", () => {
    expect(viewAllowed("farm-map", ROSES)).toBe(true);
    expect(viewAllowed("overview", ROSES)).toBe(true);
    expect(viewAllowed("forecast", ROSES)).toBe(false);
    expect(viewAllowed("farm-map", CROP)).toBe(false);
    expect(viewAllowed("overview", CROP)).toBe(true);
    const items = navForCrop(ROSES).flatMap((g) => g.items.map((i) => i.label));
    expect(items).toEqual(["Overview", "Protocols", "Approvals", "Cut Stages", "Greenhouses & Beds", "Crop Cycles", "Bed Work Orders", "Block Changes", "Farm Map", "Planting Calendars", "Weekly Plan", "Harvesting", "Machines", "Allocations", "Scan a machine"]);
  });

  it("has no Protocol Versions (crop material planning) and keeps Approvals for flowers, with Approvals unchanged elsewhere", () => {
    expect(viewAllowed("approvals", ROSES)).toBe(true);
    expect(viewAllowed("approvals", CROP)).toBe(true);
    expect(viewAllowed("protocols", ROSES)).toBe(true);
    expect(viewAllowed("protocols", CROP)).toBe(false);
    expect(viewAllowed("protocol-versions" as never, ROSES)).toBe(false);
    const flower = navForCrop(ROSES).flatMap((g) => g.items.map((i) => i.view));
    expect(flower).not.toContain("protocol-versions");
    expect(flower).toContain("approvals");
    expect(navForCrop(CROP).flatMap((g) => g.items.map((i) => i.view))).toEqual(expect.arrayContaining(["overview", "approvals", "settings"]));
  });

  const BLOCKS = {
    mode: "block" as const,
    units: [{ name: "Kariki Thika - Block 9B", label: "Block 9B", farm: "Kariki Thika", beds: 79, plants: 70863, area_planted: 3544, gross_area: 4449, varieties: 1, cycles: 1 }],
    cycles: [{ name: "CC-Kariki Thika - Block 9B-2025W39", unit: "Kariki Thika - Block 9B", unit_kind: "block" as const, farm: "Kariki Thika", variety: "110402",
      variety_name: "Solidago Carzan Glory", product: "Solidago", status: "Active", planting_date: "2025-09-22", plants: 70863, area: 3544, beds: 79 }],
    farms: [{ farm: "Kariki Thika", units: 1, beds: 79, plants: 70863, area: 3544 }],
    totals: { units: 1, beds: 79, plants: 70863, area_planted: 3544, gross_area: 4449, cycles: 1, active: 1, varieties: 1 },
  };

  it("rebuilds the Crop Cycle Dashboard for block-based cycles, with names not codes", async () => {
    vi.mocked(flowers.bedsData).mockResolvedValue(BLOCKS);
    renderPage(<BedsOverview />, true, ROSES);
    expect(await screen.findByText("Plants standing")).toBeInTheDocument();
    expect(await screen.findByText("Block 9B")).toBeInTheDocument();
    expect(screen.getAllByText("Blocks").length).toBeGreaterThan(0);
    expect(screen.getByText("Crop cycles by status")).toBeInTheDocument();
    // no desk link: the in-app Blocks & Beds page instead
    expect(screen.queryByRole("link", { name: /Classic view/ })).toBeNull();
    expect(screen.getByRole("link", { name: /Blocks & Beds/ }).getAttribute("href")).toMatch(/\/units$/);
  });

  it("lists blocks and beds", async () => {
    vi.mocked(flowers.bedsData).mockResolvedValue(BLOCKS);
    renderPage(<BedUnits />, true, ROSES);
    expect(await screen.findByRole("link", { name: "Block 9B" })).toHaveAttribute("href", expect.stringContaining("open=Block%2FKariki+Thika+-+Block+9B"));
    expect(screen.getByText("Blocks & Beds", { selector: "h1" })).toBeInTheDocument();
  });

  it("asks for Harvesting stock entries only", async () => {
    vi.mocked(flowers.getList).mockResolvedValue({ rows: [] });
    vi.mocked(flowers.itemNames).mockResolvedValue({});
    renderPage(<Harvesting />, true, ROSES);
    expect(await screen.findByText(/No harvesting yet/)).toBeInTheDocument();
    expect(vi.mocked(flowers.getList).mock.calls[0][2]?.filters).toEqual([["Stock Entry", "stock_entry_type", "=", "Harvesting"]]);
  });
});
