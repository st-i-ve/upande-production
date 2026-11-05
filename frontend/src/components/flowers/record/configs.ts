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
  /** A short Details view: just these fields, no tabs, tables, operations, workflow or editing. */
  summary?: string[];
  /** With `summary`: the Crop Protocol name to open in Crop Material Planning (empty = no link). */
  planning?: (doc: Doc) => string;
}

export const CONFIGS: Record<string, RecordConfig> = {
  // Crop material planning owns the protocol itself (growing cycle, plant and materials planning, grades and
  // losses, recalculate, calibrate). Production shows a short summary and a link to it.
  "Crop Protocol": {
    statusFields: ["custom_sf_protocol_status"],
    summary: ["farm", "variety", "crop_type", "custom_sf_protocol_status"],
    planning: (d) => String(d.name ?? ""),
  },
  "Crop Protocol Version": {
    statusFields: ["version_status"],
    summary: ["farm", "variety", "version", "version_status", "effective_from"],
    planning: (d) => String(d.crop_protocol ?? ""),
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

/** Operations that belong to crop material planning; the server still offers them, the app does not show them. */
export const PLANNING_OPERATIONS: ReadonlySet<string> = new Set(["calibrate", "generate_budget"]);

export const configFor = (doctype: string): RecordConfig => CONFIGS[doctype] ?? {};
