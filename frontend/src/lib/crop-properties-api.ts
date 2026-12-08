/**
 * Typed wrappers for `upande_production.api.crop_properties`: what a crop does (its ticked properties), the
 * settings each tick unlocks, sub-crop overrides and the crops placed in a section.
 * Every function resolves to an `Envelope<T>`; check `isError(r)` first.
 */

import { call, type Envelope } from "@/lib/frappe";

const rpc = <T>(name: string, args: Record<string, unknown> = {}): Promise<Envelope<T>> =>
  call<T>("upande_production.api.crop_properties." + name, args);

/** Property key -> 0 (off) or 1 (on). Keys are the canonical property keys (lib/properties.ts). */
export type PropertyValues = Record<string, 0 | 1>;

/** One property of the catalog: its key, its label and the settings fields it unlocks. */
export interface PropertyDef {
  key: string;
  label: string;
  settings: string[];
}

/** A non-table setting, described from the doctype meta. */
export interface SettingField {
  fieldname: string;
  label: string;
  fieldtype: string;
  /** Select options ("\n"-separated) or a Link target. */
  options?: string | null;
  description?: string | null;
  value: unknown;
  /** A fixed list to pick from (the harvest container); `clear_label` names the blank choice ("None (weighed)"). */
  choices?: string[] | null;
  clear_label?: string | null;
  /** The unit a number is in (the crop's harvest unit for the content per container). */
  unit?: string | null;
}

export interface TableColumn {
  fieldname: string;
  label: string;
  fieldtype: string;
  options?: string | null;
}

export type TableRow = Record<string, unknown>;

export interface SettingTable {
  fieldname: string;
  label: string;
  columns: TableColumn[];
  rows: TableRow[];
}

export interface CropProperty {
  key: string;
  label: string;
  value: 0 | 1;
  settings: SettingField[];
  tables: SettingTable[];
}

/** A sub-crop's override of a property: blank inherits the crop's tick. */
export type Override = "" | "Yes" | "No";

export interface SubCropOverrides {
  name: string;
  sub_crop_name: string;
  overrides: Record<string, Override>;
}

export interface CropProperties {
  crop: string;
  crop_name: string;
  can_edit: boolean;
  properties: CropProperty[];
  sub_crops: SubCropOverrides[];
}

export interface SaveCropPropertiesData {
  properties?: PropertyValues;
  values?: Record<string, unknown>;
  tables?: Record<string, TableRow[]>;
}

export interface SnapshotSection {
  name: string;
  layout: "fields" | "beds";
  properties: PropertyValues;
  dry_matter_method: string | null;
  crops: { name: string; properties: PropertyValues }[];
}

export const getPropertyCatalog = () => rpc<{ properties: PropertyDef[] }>("get_property_catalog");

export const getProperties = (field_crop: string, sub_crop?: string | null) =>
  rpc<{ properties: PropertyValues }>("get_properties", { field_crop, ...(sub_crop ? { sub_crop } : {}) });

export const getCropProperties = (field_crop: string) => rpc<CropProperties>("get_crop_properties", { field_crop });

export const saveCropProperties = (field_crop: string, data: SaveCropPropertiesData) =>
  rpc<{ name: string }>("save_crop_properties", { field_crop, data });

export const saveSubCropOverrides = (sub_crop: string, overrides: Record<string, Override>) =>
  rpc<{ name: string }>("save_sub_crop_overrides", { sub_crop, overrides });

/** Replaces the section's "Crops in this section" table with `crops`, in order. */
export const setSectionCrops = (section: string, crops: string[]) =>
  rpc<{ section: string; crops: string[] }>("set_section_crops", { section, crops });

export const setupSnapshot = () => rpc<{ sections: SnapshotSection[] }>("setup_snapshot");
