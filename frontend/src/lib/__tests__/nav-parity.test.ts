import { describe, expect, it } from "vitest";
import type { Crop } from "@/lib/api";
import { landingView, navForCrop, viewAllowed } from "@/lib/nav";
import type { SectionCrop } from "@/lib/properties";
import { LEGACY_VIEWS, VIEWS, type View } from "@/lib/router";

/**
 * Nothing changes on an existing site the day properties land: for sections shaped like today's,
 * with the properties the server's setup derives from their flags and data, the sidebar lists
 * exactly the pages the old crop_key rules listed, in the same groups and order.
 *
 * FROZEN: the old rules (lib/nav.ts before crop properties), copied here as they were. Do not edit.
 * (Only their type: they name the old views, some since renamed; `renamed` reads them as today's.)
 */
type LegacyView = string;
const LEGACY_MACHINE_VIEWS: LegacyView[] = ["machines", "allocations", "scan"];
const LEGACY_FLOWER_VIEWS: LegacyView[] = [
  "flower-overview", "greenhouses", "flower-cycles", "protocols", "cut-stages", "plan-form", "harvesting", "farm-map",
  "planting-calendars", "bed-work-orders", "block-changes",
];
const LEGACY_ONLY_FOR: Partial<Record<LegacyView, string[]>> = {
  outlook: ["avocado"],
  "block-forecast": ["avocado"],
  "harvest-calendar": ["avocado"],
  "picking-plan": ["avocado"],
  "dry-matter": ["avocado"],
  "dry-matter-monitoring": ["avocado"],
  irrigation: ["fruits-vegetables"],
  grading: ["fruits-vegetables"],
};
const LEGACY_GROUPS: { label: string; views: LegacyView[] }[] = [
  { label: "Overview", views: ["overview", "approvals"] },
  { label: "Field work", views: ["plan", "map", "supervisors", "casual-labourers", "attendance", "silage"] },
  { label: "Field logs", views: ["irrigation", "grading"] },
  { label: "Blocks", views: ["blocks", "cycles", "costs"] },
  {
    label: "Forecast",
    views: ["forecast", "outlook", "block-forecast", "harvest-calendar", "picking-plan", "dry-matter", "dry-matter-monitoring", "dry-matter-tests"],
  },
  { label: "Machines", views: LEGACY_MACHINE_VIEWS },
  { label: "Setup", views: ["settings"] },
];
const LEGACY_FLOWER_GROUPS: { label: string; views: LegacyView[] }[] = [
  { label: "Overview", views: ["flower-overview"] },
  { label: "Crop setup", views: ["protocols", "approvals", "cut-stages"] },
  { label: "Planting and beds", views: ["greenhouses", "flower-cycles", "bed-work-orders", "block-changes", "farm-map"] },
  { label: "Planning and harvest", views: ["planting-calendars", "plan-form", "harvesting"] },
  { label: "Machines", views: LEGACY_MACHINE_VIEWS },
];

function legacyIsFlowerCrop(crop?: Partial<Crop> | null): boolean {
  if (!crop) return false;
  if (crop.desk_launcher) return crop.desk_launcher === "Crop Production desk";
  return (
    (crop.unit_label === "Greenhouse" || crop.unit_label === "Block") &&
    crop.parent_unit_label === "Farm" &&
    crop.sub_unit_label === "Bed"
  ) || (crop.parent_unit_label === undefined && crop.unit_label === "Greenhouse");
}

function legacyViewAllowed(view: LegacyView, cropKey: string, crop?: Partial<Crop> | null): boolean {
  if (LEGACY_MACHINE_VIEWS.includes(view)) return true;
  const flower = legacyIsFlowerCrop(crop);
  if (view === "approvals") return true;
  if (LEGACY_FLOWER_VIEWS.includes(view)) return flower;
  if (flower) return false;
  if (view === "dry-matter-tests") return cropKey !== "avocado" && !!Number(crop?.dry_matter_testing);
  if (view === "silage") return !!Number(crop?.grown_for_silage);
  const only = LEGACY_ONLY_FOR[view];
  if (only && !only.includes(cropKey)) return false;
  return true;
}

function legacyNav(crop: Crop): { label: string; views: LegacyView[] }[] {
  return (legacyIsFlowerCrop(crop) ? LEGACY_FLOWER_GROUPS : LEGACY_GROUPS)
    .map((g) => ({ label: g.label, views: g.views.filter((v) => legacyViewAllowed(v, crop.crop_key, crop)) }))
    .filter((g) => g.views.length > 0);
}

// -- Fixtures: invented sections shaped like today's, with the properties setup derives ----------

const common = { accent_color: "#557755", icon_key: "", yield_uom: "kg", farms: [] };

const treeCrop: SectionCrop = {
  name: "Test Tree Crop", crop_name: "Test Tree Crop", color: "#2f6f3f", harvest_uom: "kg",
  properties: { uses_crop_cycles: 1, dry_matter_testing: 1, tree_yield_model: 1, has_count_sizes: 1, harvested_in_containers: 1 },
  dry_matter_method: "Tagged fruit", sub_crops: [],
};
/** Tree-crop section: fields, dry matter testing on, Yield Age rows on its varieties, count sizes, containers. */
const treeSection = (crop_key: string): Crop => ({
  ...common, name: "Test Tree Section", crop_key, unit_label: "Block", parent_unit_label: "Phase", sub_unit_label: "Block",
  desk_launcher: "Production App", uses_crop_cycles: 1, dry_matter_testing: 1, grown_for_silage: 0,
  layout: "fields",
  properties: { ...treeCrop.properties },
  dry_matter_method: "Tagged fruit",
  section_crops: [treeCrop],
});

const pivotFlags = { uses_crop_cycles: 1, has_irrigation: 1, harvest_grading: 1, harvested_in_containers: 1, dry_matter_testing: 1 } as const;
/** Multi-crop pivot section: fields, 25 mm irrigation, grades, containers, dry matter on some varieties. */
const pivotSection = (crop_key: string): Crop => ({
  ...common, name: "Test Pivot Section", crop_key, unit_label: "Block", parent_unit_label: "Pivot", sub_unit_label: "Block",
  desk_launcher: "Production App", uses_crop_cycles: 1, dry_matter_testing: 1, grown_for_silage: 0,
  layout: "fields",
  properties: { ...pivotFlags },
  dry_matter_method: "Samples",
  section_crops: [
    { name: "Test Crop P", crop_name: "Test Crop P", properties: { ...pivotFlags }, dry_matter_method: "Samples", sub_crops: [] },
    {
      name: "Test Crop Q", crop_name: "Test Crop Q", properties: { ...pivotFlags }, dry_matter_method: "Samples",
      sub_crops: [
        { name: "Test Sub Q1", sub_crop_name: "Q1", properties: { ...pivotFlags }, dry_matter_method: "Samples" },
        { name: "Test Sub Q2", sub_crop_name: "Q2", properties: { ...pivotFlags }, dry_matter_method: "Samples" },
      ],
    },
  ],
});

/** Bed section with no crops at all: greenhouse -> bed, crop cycles, cut stages from the layout. */
const bedSection = (crop_key: string): Crop => ({
  ...common, name: "Test Bed Section", crop_key, unit_label: "Greenhouse", parent_unit_label: "Farm", sub_unit_label: "Bed",
  desk_launcher: "Crop Production desk", uses_crop_cycles: 1, dry_matter_testing: 0, grown_for_silage: 0,
  layout: "beds",
  properties: { uses_crop_cycles: 1, has_cut_stages: 1 },
  dry_matter_method: "Samples",
  section_crops: [],
});

/** An old view name as today's view (lib/router LEGACY_VIEWS). */
const renamed = (v: LegacyView): View => (LEGACY_VIEWS[v] ?? v) as View;
/** Today's view and the old names that now land on it. */
const legacyNames = (v: View): LegacyView[] => [v, ...Object.keys(LEGACY_VIEWS).filter((k) => LEGACY_VIEWS[k] === v)];

const EXPECTED: Record<string, View[]> = {
  tree: ["overview", "approvals", "plan", "map", "supervisors", "casual-labourers", "attendance", "units", "cycles", "costs",
    "forecast", "outlook", "block-forecast", "harvest-calendar", "picking-plan", "dry-matter",
    "dry-matter-monitoring", "machines", "allocations", "scan", "settings"],
  pivot: ["overview", "approvals", "plan", "map", "supervisors", "casual-labourers", "attendance", "irrigation", "grading",
    "units", "cycles", "costs", "forecast", "dry-matter-tests", "machines", "allocations",
    "scan", "settings"],
  beds: ["overview", "protocols", "approvals", "cut-stages", "units", "cycles", "bed-work-orders",
    "block-changes", "farm-map", "planting-calendars", "plan", "harvesting", "machines", "allocations", "scan"],
};

// The legacy rules read the old crop keys; the new ones are given a neutral key, so nothing can lean on it.
const CASES: [string, Crop, Crop][] = [
  ["tree", treeSection("avocado"), treeSection("test-tree-section")],
  ["pivot", pivotSection("fruits-vegetables"), pivotSection("test-pivot-section")],
  ["beds", bedSection("test-bed-section"), bedSection("test-bed-section")],
];

describe("sidebar parity with the crop_key rules", () => {
  it.each(CASES)("%s section: the same groups, pages and order", (kind, legacy, now) => {
    // the units group was headed with the section's word for its units ("Blocks"); it is "Units" now (lib/unit-words)
    const old = legacyNav(legacy).map((g) => ({ label: g.label === "Blocks" ? "Units" : g.label, views: g.views.map(renamed) }));
    const fresh = navForCrop(now).map((g) => ({ label: g.label, views: g.items.map((i) => i.view) }));
    expect(fresh).toEqual(old);
    expect(fresh.flatMap((g) => g.views)).toEqual(EXPECTED[kind]);
  });

  it.each(CASES)("%s section: every view is allowed exactly as before", (kind, legacy, now) => {
    for (const v of VIEWS) {
      if (v === "setup") continue; // new: allowed everywhere, never listed
      if (v === "crop-setup") continue; // new: Add a crop, allowed everywhere, listed for managers only
      if (v === "settings" && kind === "beds") continue; // new: a beds section's crop setup, listed for managers only
      expect(viewAllowed(v, now), v).toBe(legacyNames(v).some((l) => legacyViewAllowed(l, legacy.crop_key, legacy)));
    }
  });

  it.each(CASES)("%s section: lands on the same page", (_kind, legacy, now) => {
    expect(landingView(now)).toBe(renamed(legacyIsFlowerCrop(legacy) ? "flower-overview" : "overview"));
  });
});
