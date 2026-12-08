import type { CropProperties, PropertyDef } from "@/lib/crop-properties-api";
import type { OnboardingData } from "@/lib/onboarding-api";

/** Invented records only: no client sections, crops or varieties. */
export const CATALOG: PropertyDef[] = [
  { key: "uses_crop_cycles", label: "Uses crop cycles", settings: [] },
  { key: "has_cut_stages", label: "Has cut stages", settings: ["cut_stages"] },
  { key: "harvested_in_containers", label: "Harvested in containers", settings: ["harvest_container", "content_per_container"] },
  { key: "grown_for_silage", label: "Grown for silage", settings: [] },
];

export function cropProps(over: Partial<CropProperties> = {}): CropProperties {
  return {
    crop: "Test Crop X",
    crop_name: "Test Crop X",
    can_edit: true,
    properties: [
      {
        key: "uses_crop_cycles",
        label: "Uses crop cycles",
        value: 0,
        settings: [],
        tables: [],
      },
      {
        key: "has_cut_stages",
        label: "Has cut stages",
        value: 0,
        settings: [],
        tables: [{ fieldname: "cut_stages", label: "Cut stages", columns: [{ fieldname: "value", label: "Value", fieldtype: "Data" }], rows: [] }],
      },
      {
        key: "harvested_in_containers",
        label: "Harvested in containers",
        value: 0,
        settings: [
          { fieldname: "harvest_container", label: "Harvest container", fieldtype: "Link", options: "UOM", value: "Crate", choices: ["Crate", "Bucket", "Bunch", "Bag"], clear_label: "None (weighed)" },
          { fieldname: "content_per_container", label: "Content per container", fieldtype: "Float", value: null, unit: "Kg" },
        ],
        tables: [],
      },
      { key: "grown_for_silage", label: "Grown for silage", value: 1, settings: [], tables: [] },
    ],
    sub_crops: [],
    ...over,
  };
}

export function onboardingData(over: Partial<OnboardingData> = {}): OnboardingData {
  return {
    mode: "wizard",
    completed: false,
    can_edit: true,
    sections: [
      {
        name: "Test Section A",
        crop_name: "Test Section A",
        crop_key: "test-section-a",
        layout: "fields",
        unit_label: "Plot",
        parent_unit_label: "Zone",
        sub_unit_label: null,
        accent_color: null,
        enabled: 1,
        crops: ["Test Crop X"],
        properties: { harvested_in_containers: 1 },
      },
    ],
    unit_types: ["Plot", "Zone", "House", "Bed"],
    crop_groups: [
      { name: "Fruit Crops", parent: null, sort_order: 1 },
      { name: "Vegetable Crops", parent: null, sort_order: 2 },
    ],
    crops: [
      { name: "Test Crop X", crop_name: "Test Crop X", crop_group: "Vegetable Crops", harvest_uom: "Kg", properties: { harvested_in_containers: 1, grown_for_silage: 0 }, sub_crops: [] },
      { name: "Test Crop Y", crop_name: "Test Crop Y", crop_group: "Fruit Crops", harvest_uom: "Kg", properties: {}, sub_crops: [] },
    ],
    plugins: [{ group: "Test Plug-in", label: "Programmes", url: "/app/test" }],
    labour_term: { plural: "Casual Labourers", singular: "Casual Labourer" },
    ...over,
  };
}
