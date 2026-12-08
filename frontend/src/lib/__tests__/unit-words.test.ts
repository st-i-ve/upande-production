import { describe, expect, it } from "vitest";
import { countedUnits, hasPrimary } from "@/lib/unit-words";
import { viewLabel } from "@/lib/crops";

describe("unit words", () => {
  it("names the views with neutral words, never the crop group's own land words", () => {
    // a crop group can mix pivots and blocks: its unit_label is not shown
    expect(viewLabel("units", { unit_label: "Pond" })).toBe("Units");
    expect(viewLabel("costs", { unit_label: "Pond" })).toBe("Unit Costs");
    expect(viewLabel("units", { layout: "beds", unit_label: "Greenhouse", sub_unit_label: "Bed" })).toBe("Units");
  });

  it("counts the primary units when there are any, else the leaves", () => {
    const rows: { name: string; is_group: 0 | 1; is_primary: 0 | 1 }[] = [
      { name: "GH1", is_group: 1, is_primary: 1 },
      { name: "B1", is_group: 0, is_primary: 0 },
      { name: "B2", is_group: 0, is_primary: 0 },
    ];
    expect(hasPrimary(rows)).toBe(true);
    expect(countedUnits(rows).map((r) => r.name)).toEqual(["GH1"]);
    const before = rows.map((r) => ({ ...r, is_primary: 0 as const }));
    expect(countedUnits(before).map((r) => r.name)).toEqual(["B1", "B2"]);
    expect(countedUnits([{ name: "X", is_group: 0 as const }]).map((r) => r.name)).toEqual(["X"]);
  });
});
