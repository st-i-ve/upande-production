import { describe, expect, it } from "vitest";
import type { Crop, PluginNavItem } from "@/lib/api";
import { navForCrop, pluginGroups } from "@/lib/nav";

const avocado: Crop = {
  name: "Phases", crop_key: "phases", accent_color: "#3f8f4f", icon_key: "avocado", unit_label: "Block",
  parent_unit_label: "Phase", sub_unit_label: "Block", yield_uom: "kg", dry_matter_testing: 0,
};
const flowers: Crop = { ...avocado, name: "Summer Flowers", crop_key: "summer-flowers", unit_label: "Block", parent_unit_label: "Farm", sub_unit_label: "Bed" };

const cnp: PluginNavItem[] = [
  { group: "Crop Nutrition", label: "Programmes", icon: "sprout", url: "/app/fertilizer-programme?section={section}", sections: ["Phases"] },
  { group: "Crop Nutrition", label: "Leaf Analysis", icon: "no-such-icon", url: "/nutrition_app#/{crop_key}/leaf", sections: ["Phases"] },
  { group: "Everywhere", label: "Help", icon: "leaf", url: "/help", sections: null },
];

describe("plug-in apps in the sidebar (production_nav hook)", () => {
  it("adds a plug-in's group only on the sections it is switched on for", () => {
    expect(pluginGroups(avocado, cnp).map((g) => g.label)).toEqual(["Crop Nutrition", "Everywhere"]);
    expect(pluginGroups(flowers, cnp).map((g) => g.label)).toEqual(["Everywhere"]);
  });

  it("fills the section into the link and leaves the app with a full page load", () => {
    const [nutrition] = pluginGroups(avocado, cnp);
    expect(nutrition.items.map((i) => i.href)).toEqual(["/app/fertilizer-programme?section=Phases", "/nutrition_app#/phases/leaf"]);
    expect(nutrition.items[1].icon).toBeTruthy(); // unknown icon name: a puzzle piece, never a crash
  });

  it("comes after production's own groups, and nothing is added without plug-ins", () => {
    const groups = navForCrop(avocado, cnp);
    expect(groups.at(-2)?.label).toBe("Crop Nutrition");
    expect(navForCrop(avocado).some((g) => g.label === "Crop Nutrition")).toBe(false);
  });
});
