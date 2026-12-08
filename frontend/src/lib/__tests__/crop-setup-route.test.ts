import { describe, expect, it } from "vitest";
import type { Crop } from "@/lib/api";
import { viewLabel } from "@/lib/crops";
import { navForCrop, viewAllowed } from "@/lib/nav";
import { parseRoute, routeHash } from "@/lib/router";

const base: Crop = {
  name: "Test Section A", crop_key: "test-section-a", accent_color: "#336699", icon_key: "", unit_label: "Block",
  parent_unit_label: "Farm", sub_unit_label: "Row", yield_uom: "kg", layout: "fields",
};
const items = (c: Crop, canManage: boolean) => navForCrop(c, [], null, { canManage }).flatMap((g) => g.items.map((i) => i.view));

describe("Add a crop (#/crop-setup)", () => {
  it("is reached without a crop group: the app lands it on the first one", () => {
    expect(parseRoute("#/crop-setup")).toEqual({ crop: null, view: "crop-setup" });
    expect(parseRoute("#/test-section-a/crop-setup")).toEqual({ crop: "test-section-a", view: "crop-setup" });
    expect(routeHash("test-section-a", "crop-setup")).toBe("#/test-section-a/crop-setup");
    // a crop group keyed like a view is still a crop group when a view follows
    expect(parseRoute("#/crop-setup/overview")).toEqual({ crop: "crop-setup", view: "overview" });
  });

  it("is in every layout, listed under Setup for managers only", () => {
    for (const layout of ["fields", "beds"] as const) {
      const c = { ...base, layout };
      expect(viewAllowed("crop-setup", c)).toBe(true);
      expect(items(c, true)).toContain("crop-setup");
      expect(items(c, false)).not.toContain("crop-setup");
    }
    expect(viewLabel("crop-setup")).toBe("Add a crop");
  });
});
