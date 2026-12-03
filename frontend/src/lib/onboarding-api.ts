/**
 * Typed wrappers for `upande_production.api.onboarding`: the first-run setup wizard and the review screen an
 * existing site sees. Every function resolves to an `Envelope<T>`; check `isError(r)` first.
 */

import { call, type Envelope } from "@/lib/frappe";
import type { PropertyValues } from "@/lib/crop-properties-api";

const rpc = <T>(name: string, args: Record<string, unknown> = {}): Promise<Envelope<T>> =>
  call<T>("upande_production.api.onboarding." + name, args);

export type Layout = "fields" | "beds";

export interface OnboardingSection {
  name: string;
  crop_name: string;
  crop_key: string;
  layout: Layout;
  unit_label: string | null;
  parent_unit_label: string | null;
  sub_unit_label: string | null;
  accent_color: string | null;
  enabled: 0 | 1 | boolean;
  /** The crops placed in this section (Production Field Crop names), in order. */
  crops: string[];
  properties: PropertyValues;
}

export interface OnboardingSubCrop {
  name: string;
  sub_crop_name: string;
  properties: PropertyValues;
}

export interface OnboardingCrop {
  name: string;
  crop_name: string;
  crop_group: string | null;
  harvest_uom: string | null;
  properties: PropertyValues;
  sub_crops: OnboardingSubCrop[];
}

export interface OnboardingData {
  mode: "wizard" | "review";
  completed: boolean;
  can_edit: boolean;
  sections: OnboardingSection[];
  unit_types: string[];
  /** The unit types ticked as the primary production unit (the units the dashboards count and name). */
  primary_unit_types?: string[];
  crop_groups: { name: string; parent: string | null; sort_order: number }[];
  crops: OnboardingCrop[];
  plugins: { group: string; label: string; url: string }[];
  labour_term: { plural: string; singular: string };
}

export interface SectionInput {
  name?: string;
  crop_name: string;
  layout: Layout;
  parent_unit_label?: string | null;
  unit_label: string;
  sub_unit_label?: string | null;
  accent_color?: string | null;
  /** Tick (or untick) the unit_label type as the primary production unit: the unit the dashboards count and
   *  name. A site-wide flag on Production Unit Type. Left out: unchanged. */
  unit_is_primary?: boolean;
}

export interface CropInput {
  name?: string;
  crop_name: string;
  crop_group: string;
  harvest_uom?: string | null;
}

export const getOnboarding = () => rpc<OnboardingData>("get_onboarding");

export const saveSection = (data: SectionInput) => rpc<{ name: string }>("save_section", { data });

export const saveCrop = (data: CropInput) => rpc<{ name: string }>("save_crop", { data });

export const completeOnboarding = () => rpc<{ completed: true }>("complete_onboarding");
