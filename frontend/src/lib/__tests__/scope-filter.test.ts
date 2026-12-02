import { describe, expect, it } from "vitest";
import { byScope, byUnitScope, cycleCrops, effectiveCrop, switcherShown, unitCrops, unitInScope } from "@/lib/scope-filter";

const rows = [
  { id: 1, field_crop: "Test Crop X" },
  { id: 2, field_crop: "Test Crop Y" },
  { id: 3, field_crop: null },
  { id: 4 },
];

describe("byScope", () => {
  it("keeps every row for All", () => {
    expect(byScope(rows, null).map((r) => r.id)).toEqual([1, 2, 3, 4]);
    expect(byScope(rows, undefined).map((r) => r.id)).toEqual([1, 2, 3, 4]);
    expect(byScope(rows, "").map((r) => r.id)).toEqual([1, 2, 3, 4]);
  });

  it("keeps only the scoped crop's rows; rows without a crop show only under All", () => {
    expect(byScope(rows, "Test Crop X").map((r) => r.id)).toEqual([1]);
    expect(byScope(rows, "Test Crop Z")).toEqual([]);
  });

  it("returns a new array (callers may sort it)", () => {
    expect(byScope(rows, null)).not.toBe(rows);
  });
});

describe("switcher and the page's own crop filter", () => {
  it("shows the switcher from two crops", () => {
    expect(switcherShown(undefined)).toBe(false);
    expect(switcherShown([])).toBe(false);
    expect(switcherShown([1])).toBe(false);
    expect(switcherShown([1, 2])).toBe(true);
  });

  it("the scope wins; the page's own pick counts only without a switcher", () => {
    expect(effectiveCrop("Test Crop X", "Test Crop Y", true)).toBe("Test Crop X");
    expect(effectiveCrop("Test Crop X", "Test Crop Y", false)).toBe("Test Crop X");
    expect(effectiveCrop(null, "Test Crop Y", true)).toBe("");
    expect(effectiveCrop(null, "Test Crop Y", false)).toBe("Test Crop Y");
    expect(effectiveCrop(null, "", false)).toBe("");
  });
});

describe("units and cycles", () => {
  const units = [
    { name: "B1", current_cycle: "C1", field_crop: "Test Crop X", cycles: [{ name: "C1", field_crop: "Test Crop X" }, { name: "C2", field_crop: "Test Crop Y" }] },
    { name: "B2", current_cycle: "C3", field_crop: "Test Crop Y" },
    { name: "B3", current_cycle: null, field_crop: null, cycles: [] },
  ];

  it("maps each unit to every crop growing on it, and each cycle to its crop", () => {
    const byUnit = unitCrops(units);
    expect([...byUnit.get("B1")!].sort()).toEqual(["Test Crop X", "Test Crop Y"]);
    expect([...byUnit.get("B2")!]).toEqual(["Test Crop Y"]);
    expect(byUnit.get("B3")!.size).toBe(0);
    const byCycle = cycleCrops(units);
    expect(byCycle.get("C1")).toBe("Test Crop X");
    expect(byCycle.get("C2")).toBe("Test Crop Y");
    expect(byCycle.get("C3")).toBe("Test Crop Y");
  });

  it("a unit is in scope when any of its cycles is of the crop", () => {
    expect(unitInScope(units[0], "Test Crop Y")).toBe(true);
    expect(unitInScope(units[1], "Test Crop X")).toBe(false);
    expect(unitInScope(units[2], "Test Crop X")).toBe(false);
    expect(unitInScope(units[2], null)).toBe(true);
  });

  it("narrows rows by their cycle's crop, else their unit's crops", () => {
    const maps = { byUnit: unitCrops(units), byCycle: cycleCrops(units) };
    const tests = [
      { id: "t1", unit: "B1", cycle: "C2" },
      { id: "t2", unit: "B1", cycle: null },
      { id: "t3", unit: "B2" },
      { id: "t4", unit: "B9" },
    ];
    expect(byUnitScope(tests, null, maps).map((t) => t.id)).toEqual(["t1", "t2", "t3", "t4"]);
    expect(byUnitScope(tests, "Test Crop X", maps).map((t) => t.id)).toEqual(["t2"]);
    expect(byUnitScope(tests, "Test Crop Y", maps).map((t) => t.id)).toEqual(["t1", "t2", "t3"]);
  });
});
