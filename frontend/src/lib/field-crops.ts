import type { Crop } from "@/lib/api";
import { VARIETY_FIELDS_BY_PROPERTY, hasProp, type PropertyFlags, type SectionCrop } from "@/lib/properties";

/** Does this section have more than one named crop (Fruits & Vegetables)? Only the server's flag says so: a section with
 * a single crop (Avocado) still lists it in field_crops but keeps its single-crop pages. */
export const hasFieldCrops = (crop?: Pick<Crop, "has_field_crops"> | null): boolean => !!crop && !!Number(crop.has_field_crops ?? 0);

/** "Rose · Spray rose (Red Naomi)": a cycle or task as the screens name it; whichever parts are missing are left out. */
export function cropLabel(fieldCrop?: string | null, variety?: string | null, label?: string | null, subCrop?: string | null): string {
  if (label) return label;
  const crop = fieldCrop && subCrop ? `${fieldCrop} · ${subCrop}` : fieldCrop;
  if (crop && variety) return `${crop} (${variety})`;
  return crop || variety || "";
}

/** The sub-crops of one crop in a list of crops (empty when it has none). */
export const subCropsOf = (crops: { name: string; sub_crops?: { name: string; harvest_uom: string }[] }[] | undefined, crop: string) =>
  crops?.find((c) => c.name === crop)?.sub_crops ?? [];

/** Crop picker options, headed by their crop group; disabled crops are left out unless asked for. */
export function cropPickerOptions(
  crops: { name: string; crop_name: string; crop_group?: string | null; enabled?: 0 | 1 | boolean }[] | undefined,
  { includeDisabled = false }: { includeDisabled?: boolean } = {},
): { value: string; label: string; group?: string }[] {
  return (crops ?? [])
    .filter((c) => includeDisabled || c.enabled === undefined || !!Number(c.enabled))
    .map((c) => ({ value: c.name, label: c.crop_name, ...(c.crop_group ? { group: c.crop_group } : {}) }));
}

/**
 * Per-group roll-up of per-crop rows: one line per (group, unit), sorted by group then unit. Crops with different
 * units never add together; a crop with no group rolls up under "Other".
 */
export function groupTotals(
  rows: { field_crop: string | null; uom: string | null; qty: number }[],
  crops: { name: string; crop_group?: string | null }[] | undefined,
): { group: string; uom: string | null; qty: number }[] {
  const groupOf = new Map((crops ?? []).map((c) => [c.name, c.crop_group || "Other"]));
  const sums = new Map<string, { group: string; uom: string | null; qty: number }>();
  for (const r of rows) {
    const group = (r.field_crop && groupOf.get(r.field_crop)) || "Other";
    const key = `${group}\u0000${r.uom ?? ""}`;
    const cur = sums.get(key) ?? { group, uom: r.uom, qty: 0 };
    cur.qty += r.qty;
    sums.set(key, cur);
  }
  return [...sums.values()].sort((a, b) => a.group.localeCompare(b.group) || (a.uom ?? "").localeCompare(b.uom ?? ""));
}

/** One line per (crop, unit): "Cabbage 1,200 Pieces | Potato 3,400 Kg". Units are never added together. */
export function cropTotalsText(rows: { field_crop: string | null; uom: string | null; qty: number }[], fmt: (n: number) => string): string {
  return rows
    .filter((r) => r.qty)
    .map((r) => `${r.field_crop ?? "Other"} ${fmt(r.qty)}${r.uom ? ` ${r.uom}` : ""}`)
    .join(" | ");
}

/**
 * The effective properties of a crop (or its sub-crop) among a section's crops, or null when they are not
 * known: no crop chosen, or a crop that is not one of the section's.
 */
export function cropPropsOf(
  sectionCrops: readonly SectionCrop[] | null | undefined,
  fieldCrop?: string | null,
  subCrop?: string | null,
): PropertyFlags | null {
  if (!fieldCrop) return null;
  const c = (sectionCrops ?? []).find((x) => x.name === fieldCrop);
  if (!c) return null;
  const s = subCrop ? c.sub_crops?.find((x) => x.name === subCrop) : undefined;
  return (s ?? c).properties ?? null;
}

/**
 * Is a variety field shown? A field the properties list (VARIETY_FIELDS_BY_PROPERTY) hides only when the crop's
 * properties are known, none of its properties is on and the field holds no value. Unlisted fields always show.
 */
export function varietyFieldShown(field: string, props: PropertyFlags | null | undefined, hasValue: boolean): boolean {
  const needs = VARIETY_FIELDS_BY_PROPERTY[field];
  if (!needs || !props || hasValue) return true;
  return needs.some((k) => hasProp(props, k));
}
