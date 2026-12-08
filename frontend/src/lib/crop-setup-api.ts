/**
 * Typed wrappers for `upande_production.api.crop_setup`: the "Add a crop" wizard (#/crop-setup). get_crop_setup says
 * what the wizard offers; create_crop makes the crop and everything around it in one go, or nothing.
 * Every function resolves to an `Envelope<T>`; check `isError(r)` first.
 */

import { call, type Envelope } from "@/lib/frappe";
import type { CropProperty, PropertyValues, TableRow } from "@/lib/crop-properties-api";
import type { ForecastMethod } from "@/lib/forecast-api";
import type { Layout, OnboardingSection } from "@/lib/onboarding-api";

const rpc = <T>(name: string, args: Record<string, unknown> = {}): Promise<Envelope<T>> =>
  call<T>("upande_production.api.crop_setup." + name, args);

export type HarvestPattern = "Once" | "Continuous" | "Interval";

/** A block a crop can go on (not retired, not a group of blocks). */
export interface SetupUnit {
  name: string;
  /** Its crop group now (Production Section). */
  crop: string | null;
  farm: string | null;
  unit_type: string | null;
  area_ha: number | null;
  plant_count: number | null;
  status: string;
  /** The crop group of the Active or Harvesting cycle running on it, if any. */
  running_group: string | null;
}

export interface CropSetupData {
  can_edit: boolean;
  /** Every property with the settings and tables it unlocks, described from a blank crop (all unticked). */
  properties: CropProperty[];
  /** The crop groups, each with whether it runs crop cycles. */
  sections: (OnboardingSection & { uses_crop_cycles?: 0 | 1 })[];
  crop_categories: { name: string; parent: string | null; sort_order: number }[];
  /** Existing crop names (a new crop needs a name of its own). */
  crops: string[];
  unit_types: string[];
  units: SetupUnit[];
  methods: ForecastMethod[];
  patterns: HarvestPattern[];
}

/** The forecast figures of the crop: copied onto every variety that does not give its own. */
export interface ForecastInput {
  method: ForecastMethod;
  losses_pct?: number;
  samples_correct?: 0 | 1;
  expected_yield_per_ha?: number;
  expected_yield_per_plant?: number;
  plants_per_ha?: number;
  stems_per_cut?: number;
  total_flushes?: number;
  weeks_to_first_harvest?: number;
  harvest_pattern?: HarvestPattern;
  harvest_window_weeks?: number;
  harvest_interval_weeks?: number;
  yield_by_age?: { age_years: number; kg_per_plant: number }[];
}

export interface VarietyInput {
  variety_name: string;
  /** The variety's Item; made when the site has none. Blank = an item named after the variety. */
  item?: string;
  expected_yield_per_ha?: number;
  expected_yield_per_plant?: number;
  plants_per_ha?: number;
  stems_per_cut?: number;
  total_flushes?: number;
}

export interface CreateCropPayload {
  crop: {
    crop_name: string;
    crop_group?: string;
    new_crop_group?: { group_name: string; parent?: string | null };
    harvest_uom: string;
    product?: string;
    color?: string;
  };
  group:
    | { section: string }
    | {
        new: {
          crop_name: string;
          layout: Layout;
          parent_unit_label?: string | null;
          unit_label: string;
          sub_unit_label?: string | null;
          accent_color?: string | null;
        };
      };
  properties: PropertyValues;
  /** Settings of the ticked properties only. */
  values: Record<string, unknown>;
  tables: Record<string, TableRow[]>;
  forecast: ForecastInput;
  varieties: VarietyInput[];
  units: string[];
  first_cycle?: { start_date: string; status: "Planned" | "Active"; variety?: string };
}

export interface CreatedCrop {
  crop: string;
  crop_name: string;
  crop_group: string;
  crop_key: string;
  category: string;
  product: string | null;
  varieties: string[];
  units: string[];
  cycles: string[];
}

export const getCropSetup = () => rpc<CropSetupData>("get_crop_setup");

export const createCrop = (payload: CreateCropPayload) => rpc<CreatedCrop>("create_crop", { payload });
