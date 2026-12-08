import { describe, expect, it } from "vitest";
import { countedUnits, hasPrimary, unitPlural, unitWord } from "@/lib/unit-words";
import { viewLabel } from "@/lib/crops";

describe("unit words", () => {
  it("reads the server's words, falling back to a neutral Unit", () => {
    expect(unitWord({ unit_label: "Greenhouse" })).toBe("Greenhouse");
    expect(unitPlural({ unit_label: "Greenhouse" })).toBe("Greenhouses");
    expect(unitPlural({ unit_label: "Nursery", unit_label_plural: "Nursery beds" })).toBe("Nursery beds");
    expect(unitWord(null)).toBe("Unit");
    expect(unitPlural({ unit_label: "" })).toBe("Units");
  });

  it("names the views from the section's words, not Block or Greenhouse", () => {
    expect(viewLabel("units", { unit_label: "Pond" })).toBe("Ponds");
    expect(viewLabel("costs", { unit_label: "Pond" })).toBe("Pond Costs");
    expect(viewLabel("units", { layout: "beds", unit_label: "Greenhouse", sub_unit_label: "Bed" })).toBe("Greenhouses & Beds");
    expect(viewLabel("units", { layout: "beds", unit_label: "Block", sub_unit_label: "Bed" })).toBe("Blocks & Beds");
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
