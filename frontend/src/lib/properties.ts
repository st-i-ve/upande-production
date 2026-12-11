import type { Crop } from "@/lib/api";

/**
 * Crop properties: the ticks on a Production Field Crop (a sub-crop may override them) that decide
 * which pages a section shows and which settings a crop has. The keys are the server's
 * (production/logic/crop_properties.py PROPERTY_KEYS), in the same order.
 *
 * Nothing here knows a crop or a section by name: pages are declared by the properties they need.
 */
export const PROPERTY_KEYS = [
  "uses_crop_cycles",
  "has_flowering",
  "has_stem_lengths",
  "has_cut_stages",
  "has_head_size",
  "harvested_in_containers",
  "has_count_sizes",
  "has_flushes",
  "dry_matter_testing",
  "grown_for_food",
  "grown_for_silage",
  "has_irrigation",
  "harvest_grading",
  "tree_yield_model",
] as const;

export type PropertyKey = (typeof PROPERTY_KEYS)[number];
export type PropertyFlags = Partial<Record<PropertyKey, 0 | 1 | boolean>>;

export const PROPERTY_LABELS: Record<PropertyKey, string> = {
  uses_crop_cycles: "Uses crop cycles",
  has_flowering: "Has flowering / buds",
  has_stem_lengths: "Stem length grading",
  has_cut_stages: "Has cut stages",
  has_head_size: "Head size",
  harvested_in_containers: "Harvested in containers",
  has_count_sizes: "Count sizes",
  has_flushes: "Flushes (perennial cuts)",
  dry_matter_testing: "Dry matter testing",
  grown_for_food: "Food crop (for consumption)",
  grown_for_silage: "Grown for silage",
  has_irrigation: "Irrigation",
  harvest_grading: "Graded at harvest",
  tree_yield_model: "Tree yield model (yield by tree age, fruit counts, picking plan)",
};

export type DryMatterMethod = "Samples" | "Tagged fruit";
export type SectionLayout = "fields" | "beds";

export interface SubCropProps {
  name: string;
  sub_crop_name: string;
  properties: PropertyFlags;
  dry_matter_method?: DryMatterMethod | null;
}

export interface SectionCrop {
  name: string;
  crop_name: string;
  crop_group?: string | null;
  color?: string | null;
  harvest_uom?: string | null;
  /** The crop's harvest container (a UOM: Crate, Bucket, Bunch, Bag); null when weighed or not harvested in containers. */
  harvest_container?: string | null;
  content_per_container?: number | null;
  properties: PropertyFlags;
  dry_matter_method?: DryMatterMethod | null;
  sub_crops: SubCropProps[];
}

export interface Candidate {
  properties: PropertyFlags;
  dry_matter_method?: DryMatterMethod | null;
}

export function hasProp(p: PropertyFlags | null | undefined, k: PropertyKey): boolean {
  return !!p && !!Number(p[k] ?? 0);
}

/** The section's layout: "beds" runs on the greenhouse -> bed screens, "fields" on the block screens.
 *  Read from the bootstrap's `layout`; a server that does not send it yet is read from desk_launcher,
 *  and one without that either by its units (Farm -> Greenhouse|Block -> Bed). */
export function sectionLayout(
  section: (Partial<Pick<Crop, "layout" | "desk_launcher" | "unit_label" | "parent_unit_label" | "sub_unit_label">>) | null | undefined,
): SectionLayout {
  if (!section) return "fields";
  if (section.layout === "beds" || section.layout === "fields") return section.layout;
  if (section.desk_launcher) return section.desk_launcher === "Crop Production desk" ? "beds" : "fields";
  const beds =
    ((section.unit_label === "Greenhouse" || section.unit_label === "Block") &&
      section.parent_unit_label === "Farm" &&
      section.sub_unit_label === "Bed") ||
    (section.parent_unit_label === undefined && section.unit_label === "Greenhouse");
  return beds ? "beds" : "fields";
}

function cropCandidates(c: SectionCrop): Candidate[] {
  if (c.sub_crops?.length) {
    return c.sub_crops.map((s) => ({ properties: s.properties ?? {}, dry_matter_method: s.dry_matter_method ?? c.dry_matter_method ?? null }));
  }
  return [{ properties: c.properties ?? {}, dry_matter_method: c.dry_matter_method ?? null }];
}

/** What a page is tested against: each crop of the section (a crop with sub-crops counts as its
 *  sub-crops), only the scoped crop's when a scope is given, and the section's own properties when
 *  the section has no crops. */
export function candidates(
  section: Partial<Pick<Crop, "section_crops" | "properties" | "dry_matter_method">>,
  scope?: string | null,
): Candidate[] {
  const crops = section.section_crops ?? [];
  if (!crops.length) return [{ properties: section.properties ?? {}, dry_matter_method: section.dry_matter_method ?? null }];
  const scoped = scope ? crops.filter((c) => c.name === scope) : [];
  return (scoped.length ? scoped : crops).flatMap(cropCandidates);
}

/** Variety fields shown only when one of these properties is on (or the field holds a value). */
export const VARIETY_FIELDS_BY_PROPERTY: Record<string, PropertyKey[]> = {
  is_flowering: ["has_flowering"],
  flowering_pattern: ["has_flowering"],
  flowering_interval_weeks: ["has_flowering"],
  flowering_seasons: ["has_flowering"],
  weeks_to_first_flowering: ["has_flowering"],
  weeks_flowering_to_harvest: ["has_flowering"],
  weeks_to_reflower_after_harvest: ["has_flowering"],
  growing_cycle_type: ["has_flushes"],
  weeks_in_ground: ["has_flushes"],
  establishment_weeks: ["has_flushes"],
  total_flushes: ["has_flushes"],
  stems_per_plant_life: ["has_flushes"],
  stems_per_cut: ["has_flushes"],
  harvest_weeks_per_year: ["has_flushes"],
  flushes: ["has_flushes"],
  grade_mix: ["has_stem_lengths", "harvest_grading"],
  dry_matter_testing: ["dry_matter_testing"],
  dry_matter_on: ["dry_matter_testing"],
  dry_matter_from_stage: ["dry_matter_testing"],
  dry_matter_target_pct: ["dry_matter_testing"],
  irrigation_mm_week: ["has_irrigation"],
  yield_by_age: ["tree_yield_model"],
  biennial_off_factor: ["tree_yield_model"],
  on_years: ["tree_yield_model"],
  late_crop_share_pct: ["tree_yield_model"],
  expected_yield_per_plant: ["tree_yield_model"],
  lifespan_years: ["tree_yield_model"],
};
