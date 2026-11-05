import type { Doc } from "@/lib/record-api";

/**
 * What differs per doctype in the modal. Everything else (tabs, sections, labels, child tables, which fields
 * are read-only or required) comes from the doctype's own meta, so a field added to the form shows up here.
 */
export interface RecordConfig {
  /** Fields whose value is shown as a status badge beside the title. */
  statusFields?: string[];
  /** Summary tiles above the tabs: fieldnames (only those with a value are shown). */
  headline?: (doc: Doc) => string[];
  /** Short labels for headline tiles, where the form's label is long. */
  headlineLabels?: Record<string, string>;
  /** Hidden fields to show anyway (derived figures the desk form tucks away). */
  forceShow?: string[];
  /** Fields not to show. */
  hide?: string[];
  /** A form HTML field the desk fills with JS: show these tables in its place. */
  replace?: Record<string, string[]>;
  /** Whether the record can be edited here at all (on top of permission and docstatus). */
  canEdit?: (doc: Doc) => boolean;
  /** Label of the first (untitled) tab. */
  firstTab?: string;
  /** Whether the Crop Protocol out-of-date check runs. */
  protocol?: boolean;
}

const sf = (d: Doc) => d.crop_type === "Summer Flowers";

export const CONFIGS: Record<string, RecordConfig> = {
  "Crop Protocol": {
    protocol: true,
    headline: (d) =>
      sf(d)
        ? ["farm", "plants_per_sqm", "custom_sf_weeks_planting_to_first_cut", "total_flushes", "total_stems_per_plant_life", "total_weeks_in_ground"]
        : ["farm", "plants_per_sqm", "weeks_to_first_bending", "productive_life_weeks", "weeks_between_cuts", "stems_per_cut"],
    headlineLabels: {
      plants_per_sqm: "Plants per m²",
      custom_sf_weeks_planting_to_first_cut: "Weeks to first cut",
      total_flushes: "Flushes in life",
      total_stems_per_plant_life: "Stems per plant, life",
      total_weeks_in_ground: "Croplife (weeks)",
    },
    forceShow: ["total_flushes", "total_stems_per_plant_life", "total_weeks_in_ground"],
    replace: { custom_sf_routes_html: ["custom_sf_ways", "custom_sf_way_stages"] },
  },
  "Crop Protocol Version": {
    statusFields: ["version_status"],
    headline: () => ["farm", "version", "effective_from", "plants_per_sqm_net", "total_flushes", "total_stems_per_plant_life", "total_weeks_in_ground"],
    headlineLabels: { plants_per_sqm_net: "Plants per m²", total_flushes: "Flushes in life", total_stems_per_plant_life: "Stems per plant, life", total_weeks_in_ground: "Croplife (weeks)", version: "Version" },
    forceShow: ["total_flushes", "total_stems_per_plant_life", "total_weeks_in_ground"],
    // An approved snapshot is history: only a Draft is edited (an Active one is amended into a new Draft).
    canEdit: (d) => d.version_status === "Draft",
  },
  "Planting Calendar": {
    statusFields: ["calendar_status"],
    headline: () => ["block", "farm", "planting_date", "actual_planting_date", "beds", "plants", "expected_stems_life"],
    headlineLabels: { expected_stems_life: "Stems over life" },
  },
  "Crop Cycle": {
    statusFields: ["status", "custom_sf_cycle_status"],
    // one "Planted" and one plant count: summer-flower cycles carry custom_* copies of the standard fields
    headline: (d) => [
      "farm", "custom_block",
      d.custom_planting_date ? "custom_planting_date" : "planting_date",
      d.custom_live_plant_count ? "custom_live_plant_count" : "plants_standing",
      "custom_expected_stems_life",
    ],
    headlineLabels: { custom_live_plant_count: "Live plants", custom_expected_stems_life: "Stems over life", custom_block: "Block", custom_planting_date: "Planted", planting_date: "Planted", plants_standing: "Plants standing" },
  },
  Block: {
    headline: () => ["farm", "custom_net_area_ha", "custom_total_beds", "custom_beds_occupied", "custom_beds_free", "custom_plants_standing"],
    headlineLabels: { custom_net_area_ha: "Net area (ha)", custom_total_beds: "Beds", custom_beds_occupied: "Beds occupied", custom_beds_free: "Beds free", custom_plants_standing: "Plants standing" },
  },
  Greenhouse: { headline: () => ["farm", "number_of_beds", "number_of_plants", "gross_area", "area_planted"] },
  Bed: { headline: () => ["farm", "custom_block", "status", "bed_area", "custom_plants"] },
  "Bed Work Order": {
    statusFields: ["status"],
    headline: () => ["work_type", "crop_cycle", "from_bed", "to_bed", "total_beds", "beds_done", "pct_complete"],
  },
  "Block Change Request": { statusFields: ["status"], headline: () => ["request_type", "farm", "effective_date", "status"] },
  "Stock Entry": { headline: () => ["posting_date", "stock_entry_type", "to_warehouse", "total_amount"] },
  "Production Plan Form": {},
  "Cut Stage": {},
};

export const configFor = (doctype: string): RecordConfig => CONFIGS[doctype] ?? {};
