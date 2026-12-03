/**
 * Typed wrappers for `upande_production.api.sampling`: the farm's sampling types (what is sampled, what it measures),
 * their methods (how each value is obtained) and which types, with which default method, each crop and sub-crop uses.
 * Every function resolves to an `Envelope<T>`; check `isError(r)` first.
 */

import { call, type Envelope } from "@/lib/frappe";

const rpc = <T>(name: string, args: Record<string, unknown> = {}): Promise<Envelope<T>> =>
  call<T>("upande_production.api.sampling." + name, args);

/** How a method obtains its value. */
export type Calculation = "Direct value" | "Wet and dry weights" | "Count" | "Measurement";
export type SampledItem = "Bed" | "Plant" | "Fruit" | "Unit";
export type RecordsIn = "Sampling Record" | "Dry Matter Test" | "Yield Sample";

export interface SamplingMethod {
  name: string;
  method_name: string;
  sampling_type: string;
  enabled: 0 | 1;
  calculation: Calculation;
  result_uom: string | null;
  instrument: string | null;
  sample_size: number | null;
  frequency_days: number | null;
  description: string | null;
}

export interface SamplingType {
  name: string;
  sampling_type_name: string;
  enabled: 0 | 1;
  sampled_item: SampledItem;
  measures: string | null;
  records_in: RecordsIn;
  default_method: string | null;
  description: string | null;
  methods: SamplingMethod[];
}

export interface SamplingCatalog {
  can_edit: boolean;
  calculations: Calculation[];
  sampled_items: SampledItem[];
  records_in: RecordsIn[];
  types: SamplingType[];
}

/** One row of a crop's (or sub-crop's) Sampling table. Blank method / size / frequency follow the type and method. */
export interface CropSamplingRow {
  sampling_type: string;
  default_method: string | null;
  sample_size: number | null;
  frequency_days: number | null;
}

/** What a row resolves to (logic/sampling.py resolve). */
export interface EffectiveSampling {
  sampling_type: string;
  method: string | null;
  method_name: string | null;
  calculation: Calculation | null;
  result_uom: string | null;
  sample_size: number | null;
  frequency_days: number | null;
  source: "crop" | "sub_crop";
}

export interface CropSampling {
  field_crop: string;
  crop_name: string;
  can_edit: boolean;
  rows: CropSamplingRow[];
  effective: EffectiveSampling[];
  sub_crops: { name: string; sub_crop_name: string; rows: CropSamplingRow[]; effective: EffectiveSampling[] }[];
}

export type SamplingTypeInput = Partial<Omit<SamplingType, "methods">> & { sampling_type_name?: string };
export type SamplingMethodInput = Partial<SamplingMethod> & { sampling_type: string; is_default?: 0 | 1 };

export const CALCULATION_HINTS: Record<Calculation, string> = {
  "Direct value": "Entered as read: a machine or meter gives the value.",
  "Wet and dry weights": "Wet and dry weights are entered; the % is computed.",
  Count: "A whole number counted.",
  Measurement: "A measured value in the method's unit.",
};

export const getSamplingCatalog = () => rpc<SamplingCatalog>("get_sampling_catalog");
export const saveSamplingType = (data: SamplingTypeInput) => rpc<{ name: string }>("save_sampling_type", { data });
export const deleteSamplingType = (name: string) => rpc<{ deleted: string }>("delete_sampling_type", { name });
export const saveSamplingMethod = (data: SamplingMethodInput) => rpc<{ name: string }>("save_sampling_method", { data });
export const deleteSamplingMethod = (name: string) => rpc<{ deleted: string }>("delete_sampling_method", { name });
export const getCropSampling = (fieldCrop: string) => rpc<CropSampling>("get_crop_sampling", { field_crop: fieldCrop });
export const saveCropSampling = (fieldCrop: string, rows: CropSamplingRow[], subCrop?: string | null) =>
  rpc<{ name: string; rows: CropSamplingRow[] }>("save_crop_sampling", { field_crop: fieldCrop, rows, ...(subCrop ? { sub_crop: subCrop } : {}) });

/** The method a row resolves to on screen: its own when it is an enabled method of the type, else the type's default, else
 *  the type's first enabled method (the same rule as logic/sampling.py). */
export function rowMethod(row: Pick<CropSamplingRow, "default_method">, type: SamplingType | undefined): string | null {
  if (!type) return null;
  const enabled = type.methods.filter((m) => !!Number(m.enabled));
  if (row.default_method && enabled.some((m) => m.name === row.default_method)) return row.default_method;
  if (type.default_method && enabled.some((m) => m.name === type.default_method)) return type.default_method;
  return enabled[0]?.name ?? null;
}
