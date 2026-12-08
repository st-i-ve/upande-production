import type { CropProperty } from "@/lib/crop-properties-api";
import type { CropSetupData } from "@/lib/crop-setup-api";

/** Invented records only: no client crop groups, crops, varieties or blocks. */
const PROPERTIES: CropProperty[] = [
  { key: "uses_crop_cycles", label: "Uses crop cycles", value: 0, settings: [], tables: [] },
  {
    key: "harvested_in_containers",
    label: "Harvested in containers",
    value: 0,
    settings: [
      { fieldname: "harvest_container", label: "Harvest container", fieldtype: "Link", options: "UOM", value: null, choices: ["Crate", "Bucket"], clear_label: "None (weighed)" },
      { fieldname: "content_per_container", label: "Content per container", fieldtype: "Float", value: null },
    ],
    tables: [],
  },
  { key: "has_flushes", label: "Flushes (perennial cuts)", value: 0, settings: [
    { fieldname: "weeks_between_cuts", label: "Weeks between cuts", fieldtype: "Int", value: null },
    { fieldname: "flushes_per_planting", label: "Flushes per planting", fieldtype: "Int", value: null },
  ], tables: [] },
  { key: "dry_matter_testing", label: "Dry matter testing", value: 0, settings: [
    { fieldname: "dry_matter_target_pct", label: "Dry matter target %", fieldtype: "Float", value: null },
    { fieldname: "dry_matter_max_pct", label: "Dry matter maximum %", fieldtype: "Float", value: null },
  ], tables: [] },
  { key: "has_irrigation", label: "Irrigation", value: 0, settings: [{ fieldname: "irrigation_mm_week", label: "Irrigation mm per week", fieldtype: "Float", value: null }], tables: [] },
  {
    key: "harvest_grading",
    label: "Graded at harvest",
    value: 0,
    settings: [],
    tables: [{ fieldname: "grades", label: "Grades", columns: [{ fieldname: "grade", label: "Grade", fieldtype: "Data" }], rows: [] }],
  },
  {
    key: "has_count_sizes",
    label: "Count sizes",
    value: 0,
    settings: [],
    tables: [{ fieldname: "count_sizes", label: "Count sizes", columns: [{ fieldname: "count_size", label: "Count size", fieldtype: "Data" }], rows: [] }],
  },
  { key: "tree_yield_model", label: "Tree yield model", value: 0, settings: [{ fieldname: "price_per_kg", label: "Price per kg", fieldtype: "Currency", value: null }], tables: [] },
];

export function setupData(over: Partial<CropSetupData> = {}): CropSetupData {
  return {
    can_edit: true,
    properties: PROPERTIES.map((p) => ({ ...p, settings: p.settings.map((s) => ({ ...s })), tables: p.tables.map((t) => ({ ...t })) })),
    sections: [
      {
        name: "Test Group A",
        crop_name: "Test Group A",
        crop_key: "test-group-a",
        layout: "fields",
        unit_label: "Plot",
        parent_unit_label: null,
        sub_unit_label: null,
        accent_color: "#335533",
        enabled: 1,
        crops: ["Test Crop X"],
        properties: {},
        uses_crop_cycles: 1,
      },
      {
        name: "Test Group B",
        crop_name: "Test Group B",
        crop_key: "test-group-b",
        layout: "fields",
        unit_label: "Hive",
        parent_unit_label: null,
        sub_unit_label: null,
        accent_color: null,
        enabled: 1,
        crops: [],
        properties: {},
        uses_crop_cycles: 0,
      },
    ],
    crop_categories: [
      { name: "Test Category", parent: null, sort_order: 0 },
      { name: "Test Sub Category", parent: "Test Category", sort_order: 1 },
    ],
    crops: ["Test Crop X"],
    unit_types: ["Plot", "Hive"],
    units: [
      { name: "Test Plot 1", crop: "Test Group A", farm: null, unit_type: "Plot", area_ha: 2, plant_count: 100, status: "Active", running_group: null },
      { name: "Test Plot 2", crop: "Test Group A", farm: null, unit_type: "Plot", area_ha: 1, plant_count: 50, status: "Active", running_group: "Test Group B" },
    ],
    methods: ["Tree model", "Per hectare", "Per plant", "Per cut", "Manual"],
    patterns: ["Once", "Continuous", "Interval"],
    ...over,
  };
}
