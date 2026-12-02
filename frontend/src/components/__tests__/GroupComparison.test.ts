import { describe, expect, it } from "vitest";
import { groupRows, hasGroupFigures } from "@/components/overview/GroupComparison";
import type { OverviewBlock } from "@/lib/api";

const block = (unit: string, parent: string | null, area_ha: number, harvest = 0, labour = 0): OverviewBlock => ({
  unit, unit_type: "Block", parent, area_ha, cycle: null, item: null, tasks_open: 0, labour_cost_season: labour, harvest_qty_season: harvest,
});

describe("groupRows", () => {
  it("sums each parent's leaf units and divides by their area", () => {
    const rows = groupRows([block("A1", "A", 2, 100, 40), block("A2", "A", 3, 400, 60), block("B1", "B", 1, 50)]);
    const a = rows.find((r) => r.group === "A")!;
    expect(a).toMatchObject({ area: 5, units: 2, harvest: 500, harvestHa: 100, labourHa: 20 });
    expect(rows.find((r) => r.group === "B")!.harvestHa).toBe(50);
  });

  it("skips a group unit that already sums its children", () => {
    const rows = groupRows([block("A", "Farm", 5, 500), block("A1", "A", 5, 500)]);
    expect(rows.map((r) => r.group)).toEqual(["A"]);
    expect(rows[0].harvest).toBe(500);
  });

  it("has nothing to compare with no harvest, or labour hidden from who cannot see pay", () => {
    const rows = groupRows([block("A1", "A", 1, 0, 10), block("B1", "B", 1, 0, 0)]);
    expect(hasGroupFigures(rows, false)).toBe(false);
    expect(hasGroupFigures(rows, true)).toBe(true);
  });
});
