import { describe, expect, it } from "vitest";
import type { Crop } from "@/lib/api";
import { isBedsSection, cropUsesCycles, viewLabel } from "@/lib/crops";
import { landingView, navForCrop, viewAllowed, VIEW_RULES } from "@/lib/nav";
import {
  PROPERTY_KEYS,
  PROPERTY_LABELS,
  VARIETY_FIELDS_BY_PROPERTY,
  candidates,
  hasProp,
  sectionLayout,
  type PropertyFlags,
  type SectionCrop,
} from "@/lib/properties";
import { VIEWS, type View } from "@/lib/router";

const base: Crop = {
  name: "Test Section A", crop_key: "test-section-a", accent_color: "#336699", icon_key: "", unit_label: "Block",
  parent_unit_label: "Farm", sub_unit_label: "Row", yield_uom: "kg", layout: "fields",
};
const section = (over: Partial<Crop> = {}): Crop => ({ ...base, ...over });
const fieldCrop = (name: string, properties: PropertyFlags, over: Partial<SectionCrop> = {}): SectionCrop => ({
  name, crop_name: name, properties, sub_crops: [], ...over,
});
const views = (c: Crop, scope: string | null = null) => navForCrop(c, [], scope).flatMap((g) => g.items.map((i) => i.view));

describe("property keys", () => {
  it("lists the thirteen keys in the server's order, each labelled", () => {
    expect(PROPERTY_KEYS).toEqual([
      "uses_crop_cycles", "has_flowering", "has_stem_lengths", "has_cut_stages", "has_head_size",
      "harvested_in_containers", "has_count_sizes", "has_flushes", "dry_matter_testing", "grown_for_food", "grown_for_silage", "has_irrigation",
      "harvest_grading", "tree_yield_model",
    ]);
    for (const k of PROPERTY_KEYS) expect(PROPERTY_LABELS[k]).toBeTruthy();
  });

  it("reads 0, 1 and booleans", () => {
    expect(hasProp({ has_irrigation: 1 }, "has_irrigation")).toBe(true);
    expect(hasProp({ has_irrigation: true }, "has_irrigation")).toBe(true);
    expect(hasProp({ has_irrigation: 0 }, "has_irrigation")).toBe(false);
    expect(hasProp(null, "has_irrigation")).toBe(false);
  });

  it("maps variety fields to the properties that show them", () => {
    expect(VARIETY_FIELDS_BY_PROPERTY.grade_mix).toEqual(["has_stem_lengths", "harvest_grading"]);
    expect(VARIETY_FIELDS_BY_PROPERTY.yield_by_age).toEqual(["tree_yield_model"]);
    expect(VARIETY_FIELDS_BY_PROPERTY.flushes).toEqual(["has_flushes"]);
    expect(VARIETY_FIELDS_BY_PROPERTY.irrigation_mm_week).toEqual(["has_irrigation"]);
    expect(VARIETY_FIELDS_BY_PROPERTY.weeks_to_reflower_after_harvest).toEqual(["has_flowering"]);
    expect(VARIETY_FIELDS_BY_PROPERTY.dry_matter_from_stage).toEqual(["dry_matter_testing"]);
  });
});

describe("view rules (one rule per view)", () => {
  it("has a rule for every view", () => {
    for (const v of VIEWS) expect(VIEW_RULES[v], v).toBeTruthy();
  });

  it("shows the shared views on both layouts", () => {
    for (const v of ["overview", "units", "plan", "approvals", "machines", "allocations", "scan", "setup", "settings"] as View[]) {
      expect(viewAllowed(v, section()), v).toBe(true);
      expect(viewAllowed(v, section({ layout: "beds" })), v).toBe(true);
    }
  });

  it("always shows the fields views on a fields section, and never on a beds section", () => {
    const always: View[] = ["map", "supervisors", "casual-labourers", "attendance", "costs", "forecast"];
    for (const v of always) {
      expect(viewAllowed(v, section({ properties: {} })), v).toBe(true);
      expect(viewAllowed(v, section({ layout: "beds", properties: {} })), v).toBe(false);
    }
  });

  it("always shows the beds views on a beds section, and never on a fields section", () => {
    const always: View[] = ["protocols", "harvesting", "farm-map", "planting-calendars", "bed-work-orders", "block-changes"];
    for (const v of always) {
      expect(viewAllowed(v, section({ layout: "beds", properties: {} })), v).toBe(true);
      expect(viewAllowed(v, section({ properties: {} })), v).toBe(false);
    }
  });

  it("both: cycles needs uses_crop_cycles", () => {
    for (const layout of ["fields", "beds"] as const) {
      expect(viewAllowed("cycles", section({ layout, properties: { uses_crop_cycles: 1 } })), layout).toBe(true);
      expect(viewAllowed("cycles", section({ layout, properties: {} })), layout).toBe(false);
    }
  });

  it.each([
    ["silage", "grown_for_silage"],
    ["irrigation", "has_irrigation"],
    ["grading", "harvest_grading"],
    ["outlook", "tree_yield_model"],
    ["block-forecast", "tree_yield_model"],
    ["harvest-calendar", "tree_yield_model"],
    ["picking-plan", "tree_yield_model"],
  ] as [View, keyof PropertyFlags][])("fields: %s needs %s", (v, k) => {
    expect(viewAllowed(v, section({ properties: { [k]: 1 } }))).toBe(true);
    expect(viewAllowed(v, section({ properties: {} }))).toBe(false);
    expect(viewAllowed(v, section({ layout: "beds", properties: { [k]: 1 } }))).toBe(false);
  });

  it.each([
    ["cut-stages", "has_cut_stages"],
  ] as [View, keyof PropertyFlags][])("beds: %s needs %s", (v, k) => {
    expect(viewAllowed(v, section({ layout: "beds", properties: { [k]: 1 } }))).toBe(true);
    expect(viewAllowed(v, section({ layout: "beds", properties: {} }))).toBe(false);
    expect(viewAllowed(v, section({ properties: { [k]: 1 } }))).toBe(false);
  });

  it("splits dry matter pages by method", () => {
    const tagged = section({ properties: { dry_matter_testing: 1 }, dry_matter_method: "Tagged fruit" });
    const samples = section({ properties: { dry_matter_testing: 1 }, dry_matter_method: "Samples" });
    const blank = section({ properties: { dry_matter_testing: 1 }, dry_matter_method: null });
    const off = section({ properties: { dry_matter_testing: 0 }, dry_matter_method: "Tagged fruit" });
    for (const v of ["dry-matter", "dry-matter-monitoring"] as View[]) {
      expect(viewAllowed(v, tagged), v).toBe(true);
      expect(viewAllowed(v, samples), v).toBe(false);
      expect(viewAllowed(v, off), v).toBe(false);
    }
    expect(viewAllowed("dry-matter-tests", samples)).toBe(true);
    expect(viewAllowed("dry-matter-tests", blank)).toBe(true);
    expect(viewAllowed("dry-matter-tests", tagged)).toBe(false);
  });

  it("allows setup everywhere but never lists it in a group", () => {
    expect(views(section())).not.toContain("setup");
    expect(views(section({ layout: "beds" }))).not.toContain("setup");
    expect(viewLabel("setup")).toBe("Setup");
  });

  it("lists Settings on a beds section for a manager only, and on a fields section for everyone", () => {
    const beds = section({ layout: "beds" });
    expect(views(beds)).not.toContain("settings");
    expect(navForCrop(beds, [], null, { canManage: true }).flatMap((g) => g.items.map((i) => i.view))).toContain("settings");
    expect(navForCrop(beds, [], null, { canManage: true }).map((g) => g.label).at(-1)).toBe("Setup");
    expect(views(section())).toContain("settings");
    // a manager also gets Add a crop, last in Setup
    expect(navForCrop(section(), [], null, { canManage: true }).flatMap((g) => g.items.map((i) => i.view))).toEqual([...views(section()), "crop-setup"]);
  });

  it("refuses an unknown view", () => {
    expect(viewAllowed("no-such-view" as View, section())).toBe(false);
  });
});

describe("crops of a section", () => {
  const multi = section({
    properties: { has_irrigation: 1, dry_matter_testing: 1, uses_crop_cycles: 1 },
    section_crops: [
      fieldCrop("Test Crop X", { uses_crop_cycles: 1, has_irrigation: 1 }),
      fieldCrop("Test Crop Y", { uses_crop_cycles: 1, dry_matter_testing: 1 }, { dry_matter_method: "Samples" }),
      // a crop with sub-crops counts by its sub-crops, not by its own ticks
      fieldCrop("Test Crop Z", { uses_crop_cycles: 1, grown_for_silage: 1 }, {
        sub_crops: [
          { name: "Test Sub Z1", sub_crop_name: "Z1", properties: { uses_crop_cycles: 1 } },
          { name: "Test Sub Z2", sub_crop_name: "Z2", properties: { uses_crop_cycles: 1, harvest_grading: 1 } },
        ],
      }),
    ],
  });

  it("evaluates per candidate, sub-crops in place of their crop", () => {
    expect(candidates(multi)).toHaveLength(4);
    expect(viewAllowed("irrigation", multi)).toBe(true);
    expect(viewAllowed("dry-matter-tests", multi)).toBe(true);
    expect(viewAllowed("grading", multi)).toBe(true);
    // the crop's own silage tick is not read: its sub-crops have no silage
    expect(viewAllowed("silage", multi)).toBe(false);
  });

  it("needs one candidate to hold every property a view needs", () => {
    const split = section({
      section_crops: [
        fieldCrop("Test Crop X", { dry_matter_testing: 1 }, { dry_matter_method: "Tagged fruit" }),
        fieldCrop("Test Crop Y", { dry_matter_testing: 0 }, { dry_matter_method: "Samples" }),
      ],
    });
    expect(viewAllowed("dry-matter-tests", split)).toBe(false);
    expect(viewAllowed("dry-matter", split)).toBe(true);
  });

  it("a scope hides views the scoped crop lacks, All keeps them", () => {
    expect(viewAllowed("irrigation", multi, "Test Crop X")).toBe(true);
    expect(viewAllowed("irrigation", multi, "Test Crop Y")).toBe(false);
    expect(viewAllowed("grading", multi, "Test Crop Z")).toBe(true);
    expect(viewAllowed("grading", multi, "Test Crop X")).toBe(false);
    expect(views(multi)).toEqual(expect.arrayContaining(["irrigation", "grading", "dry-matter-tests"]));
    expect(views(multi, "Test Crop Y")).not.toContain("irrigation");
    expect(views(multi, "Test Crop Y")).toContain("dry-matter-tests");
    expect(views(multi, null)).toEqual(views(multi));
  });

  it("a sub-crop takes its crop's dry matter method when it has none", () => {
    const s = section({
      section_crops: [
        fieldCrop("Test Crop X", { dry_matter_testing: 1 }, {
          dry_matter_method: "Tagged fruit",
          sub_crops: [{ name: "Test Sub X1", sub_crop_name: "X1", properties: { dry_matter_testing: 1 } }],
        }),
      ],
    });
    expect(viewAllowed("dry-matter-monitoring", s)).toBe(true);
    expect(viewAllowed("dry-matter-tests", s)).toBe(false);
  });

  it("falls back to the section's properties when it has no crops", () => {
    const empty = section({ properties: { tree_yield_model: 1 }, section_crops: [] });
    expect(viewAllowed("outlook", empty)).toBe(true);
    expect(viewAllowed("irrigation", empty)).toBe(false);
    expect(viewAllowed("outlook", section({ properties: undefined }))).toBe(false);
  });
});

describe("layout", () => {
  it("reads layout, then desk_launcher, then the units", () => {
    expect(sectionLayout(section({ layout: "beds" }))).toBe("beds");
    expect(sectionLayout(section({ layout: undefined, desk_launcher: "Crop Production desk" }))).toBe("beds");
    expect(sectionLayout(section({ layout: undefined, desk_launcher: "Production App" }))).toBe("fields");
    expect(sectionLayout(section({ layout: undefined, unit_label: "Greenhouse", parent_unit_label: "Farm", sub_unit_label: "Bed" }))).toBe("beds");
    expect(sectionLayout(section({ layout: undefined }))).toBe("fields");
  });

  it("drives the groups, the landing view and isBedsSection", () => {
    const beds = section({ layout: undefined, desk_launcher: "Crop Production desk", properties: { uses_crop_cycles: 1, has_cut_stages: 1 } });
    expect(isBedsSection(beds)).toBe(true);
    expect(landingView(beds)).toBe("overview");
    expect(landingView(section())).toBe("overview");
    expect(navForCrop(beds).map((g) => g.label)).toEqual(["Overview", "Crop setup", "Planting and beds", "Planning and harvest", "Machines"]);
    expect(navForCrop(section({ properties: {} })).map((g) => g.label)).toEqual(["Overview", "Field work", "Units", "Forecast", "Machines", "Setup"]);
  });

  it("cropUsesCycles prefers the property", () => {
    expect(cropUsesCycles(section({ uses_crop_cycles: 1, properties: { uses_crop_cycles: 0 } }))).toBe(false);
    expect(cropUsesCycles(section({ uses_crop_cycles: 0, properties: { uses_crop_cycles: 1 } }))).toBe(true);
    expect(cropUsesCycles(section({ uses_crop_cycles: 0 }))).toBe(false);
    expect(cropUsesCycles(section({}))).toBe(true);
  });
});

describe("no crop names in the shell", () => {
  const sources = import.meta.glob(["../nav.ts", "../crops.ts", "../properties.ts", "../crop-scope.ts"], {
    query: "?raw", import: "default", eager: true,
  }) as Record<string, string>;

  it("reads the sources", () => {
    expect(Object.keys(sources)).toHaveLength(4);
  });

  it.each(["avocado", "fruits-vegetables", "roses", "summer-flowers"])("never names %s", (word) => {
    for (const [file, text] of Object.entries(sources)) expect(text.toLowerCase(), file).not.toContain(word);
  });
});
