import { describe, expect, it } from "vitest";
import { cropLabel, cropPickerOptions, cropPropsOf, cropTotalsText, groupTotals, hasFieldCrops, subCropsOf, varietyFieldShown } from "@/lib/field-crops";

describe("field crops", () => {
  it("a section has crops when the server says so or lists them", () => {
    expect(hasFieldCrops(null)).toBe(false);
    expect(hasFieldCrops({})).toBe(false);
    expect(hasFieldCrops({ has_field_crops: 1 })).toBe(true);
    expect(hasFieldCrops({ has_field_crops: 0, field_crops: [{ name: "Avocado" }] } as never)).toBe(false);
    expect(hasFieldCrops({ field_crops: [{ name: "Cabbage" }] } as never)).toBe(false);
  });

  it("names a cycle or task as crop and variety", () => {
    expect(cropLabel("Cabbage", "Gloria F1")).toBe("Cabbage (Gloria F1)");
    expect(cropLabel("Cabbage", null)).toBe("Cabbage");
    expect(cropLabel(null, "Hass")).toBe("Hass");
    expect(cropLabel("Cabbage", "Gloria F1", "Server label")).toBe("Server label");
  });

  it("keeps pieces and kg apart", () => {
    const text = cropTotalsText(
      [
        { field_crop: "Cabbage", uom: "Pieces", qty: 1200 },
        { field_crop: "Potato", uom: "Kg", qty: 3400 },
        { field_crop: "Maize", uom: "Kg", qty: 0 },
      ],
      (n) => n.toLocaleString("en"),
    );
    expect(text).toBe("Cabbage 1,200 Pieces | Potato 3,400 Kg");
  });

  it("names a sub-crop between the crop and the variety", () => {
    expect(cropLabel("Rose", "Red Naomi", null, "Spray rose")).toBe("Rose · Spray rose (Red Naomi)");
    expect(cropLabel("Rose", null, null, "Spray rose")).toBe("Rose · Spray rose");
  });

  const crops = [
    { name: "Cabbage", crop_group: "Vegetable Crops", sub_crops: [] },
    { name: "Potato", crop_group: "Vegetable Crops" },
    { name: "Onion", crop_group: "Vegetable Crops" },
    { name: "Rose", crop_group: "Floriculture", sub_crops: [{ name: "Spray rose", harvest_uom: "Stem" }] },
  ];

  it("rolls totals up per group and never adds different units", () => {
    const out = groupTotals(
      [
        { field_crop: "Cabbage", uom: "Pieces", qty: 1200 },
        { field_crop: "Potato", uom: "Kg", qty: 3400 },
        { field_crop: "Onion", uom: "Kg", qty: 600 },
        { field_crop: "Rose", uom: "Stem", qty: 50 },
        { field_crop: "Cabbage", uom: "Pieces", qty: 300 },
      ],
      crops,
    );
    expect(out).toEqual([
      { group: "Floriculture", uom: "Stem", qty: 50 },
      { group: "Vegetable Crops", uom: "Kg", qty: 4000 },
      { group: "Vegetable Crops", uom: "Pieces", qty: 1500 },
    ]);
  });

  it("lists a crop's sub-crops and groups picker options", () => {
    expect(subCropsOf(crops, "Rose").map((s) => s.name)).toEqual(["Spray rose"]);
    expect(subCropsOf(crops, "Potato")).toEqual([]);
    const opts = cropPickerOptions([{ name: "Rose", crop_name: "Rose", crop_group: "Floriculture", enabled: 1 }, { name: "Old", crop_name: "Old", crop_group: null, enabled: 0 }]);
    expect(opts).toEqual([{ value: "Rose", label: "Rose", group: "Floriculture" }]);
  });
});

describe("variety fields by property", () => {
  const sectionCrops = [
    { name: "Test Crop X", crop_name: "Test Crop X", properties: { has_flowering: 1 as const }, sub_crops: [] },
    {
      name: "Test Crop Y",
      crop_name: "Test Crop Y",
      properties: { has_flowering: 0 as const },
      sub_crops: [{ name: "Test Sub Y1", sub_crop_name: "Test Sub Y1", properties: { has_flowering: 1 as const } }],
    },
  ];

  it("reads a crop's or sub-crop's properties, or none when not known", () => {
    expect(cropPropsOf(sectionCrops, "Test Crop X")).toEqual({ has_flowering: 1 });
    expect(cropPropsOf(sectionCrops, "Test Crop Y")).toEqual({ has_flowering: 0 });
    expect(cropPropsOf(sectionCrops, "Test Crop Y", "Test Sub Y1")).toEqual({ has_flowering: 1 });
    expect(cropPropsOf(sectionCrops, "Test Crop Y", "Unknown sub")).toEqual({ has_flowering: 0 });
    expect(cropPropsOf(sectionCrops, "")).toBeNull();
    expect(cropPropsOf(sectionCrops, "Not in this section")).toBeNull();
    expect(cropPropsOf(undefined, "Test Crop X")).toBeNull();
  });

  it("hides a listed field only when the properties are known, all off, and the field is empty", () => {
    expect(varietyFieldShown("is_flowering", { has_flowering: 0 }, false)).toBe(false);
    expect(varietyFieldShown("is_flowering", { has_flowering: 1 }, false)).toBe(true);
    expect(varietyFieldShown("is_flowering", { has_flowering: 0 }, true)).toBe(true);
    expect(varietyFieldShown("is_flowering", null, false)).toBe(true);
    // grade_mix shows for either of its properties
    expect(varietyFieldShown("grade_mix", { harvest_grading: 1 }, false)).toBe(true);
    expect(varietyFieldShown("grade_mix", { has_stem_lengths: true }, false)).toBe(true);
    expect(varietyFieldShown("grade_mix", {}, false)).toBe(false);
    // unlisted fields always show
    expect(varietyFieldShown("plants_per_m2", {}, false)).toBe(true);
  });
});
