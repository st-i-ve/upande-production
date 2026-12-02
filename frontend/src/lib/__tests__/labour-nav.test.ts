import { describe, expect, it } from "vitest";
import type { Crop } from "@/lib/api";
import { navForCrop, viewAllowed } from "@/lib/nav";

const fieldsSection: Crop = {
  name: "Test Section A", crop_key: "test-section-a", accent_color: "#3f8f4f", icon_key: "leaf", unit_label: "Block",
  parent_unit_label: "Pivot", sub_unit_label: "Block", yield_uom: "kg", dry_matter_testing: 0,
};

describe("labour pay navigation", () => {
  it("lists Attendance under Field work, after Casual Labourers", () => {
    const field = navForCrop(fieldsSection).find((g) => g.label === "Field work")!;
    const labels = field.items.map((i) => i.label);
    expect(labels.indexOf("Attendance")).toBe(labels.indexOf("Casual Labourers") + 1);
  });

  it("is allowed for fields sections and not for beds sections", () => {
    expect(viewAllowed("attendance", fieldsSection)).toBe(true);
    const beds = { ...fieldsSection, crop_key: "test-section-b", unit_label: "Greenhouse", parent_unit_label: "Farm", sub_unit_label: "Bed" };
    expect(viewAllowed("attendance", beds)).toBe(false);
  });
});
