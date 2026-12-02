import { describe, expect, it } from "vitest";
import type { Crop, PluginNavItem } from "@/lib/api";
import { navForCrop, pluginGroups } from "@/lib/nav";

const fieldsSection: Crop = {
  name: "Test Section A", crop_key: "test-section-a", accent_color: "#3f8f4f", icon_key: "leaf", unit_label: "Block",
  parent_unit_label: "Phase", sub_unit_label: "Block", yield_uom: "kg", dry_matter_testing: 0,
};
const flowers: Crop = { ...fieldsSection, name: "Test Section B", crop_key: "test-section-b", unit_label: "Block", parent_unit_label: "Farm", sub_unit_label: "Bed" };

const cnp: PluginNavItem[] = [
  { group: "Crop Nutrition", label: "Programmes", icon: "sprout", url: "/app/fertilizer-programme?section={section}", sections: ["Test Section A"] },
  { group: "Crop Nutrition", label: "Leaf Analysis", icon: "no-such-icon", url: "/nutrition_app#/{crop_key}/leaf", sections: ["Test Section A"] },
  { group: "Everywhere", label: "Help", icon: "leaf", url: "/help", sections: null },
];

describe("plug-in apps in the sidebar (production_nav hook)", () => {
  it("adds a plug-in's group only on the sections it is switched on for", () => {
    expect(pluginGroups(fieldsSection, cnp).map((g) => g.label)).toEqual(["Crop Nutrition", "Everywhere"]);
    expect(pluginGroups(flowers, cnp).map((g) => g.label)).toEqual(["Everywhere"]);
  });

  it("fills the section into the link and leaves the app with a full page load", () => {
    const [nutrition] = pluginGroups(fieldsSection, cnp);
    expect(nutrition.items.map((i) => i.href)).toEqual(["/app/fertilizer-programme?section=Test%20Section%20A", "/nutrition_app#/test-section-a/leaf"]);
    expect(nutrition.items[1].icon).toBeTruthy(); // unknown icon name: a puzzle piece, never a crash
  });

  it("comes after production's own groups, and nothing is added without plug-ins", () => {
    const groups = navForCrop(fieldsSection, cnp);
    expect(groups.at(-2)?.label).toBe("Crop Nutrition");
    expect(navForCrop(fieldsSection).some((g) => g.label === "Crop Nutrition")).toBe(false);
  });
});
