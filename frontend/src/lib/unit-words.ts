/**
 * What a section's units are called and which of them the dashboards count.
 *
 * The words come from the server (bootstrap unit_label / parent_unit_label / sub_unit_label): it reads them from
 * the section's primary units (Production Unit Type > Primary production unit) and falls back to the typed
 * labels, then "Unit". Pages read the words through here instead of naming Block or Greenhouse themselves.
 */

import type { Crop } from "@/lib/api";

export function pluralise(word: string): string {
  if (!word) return word;
  if (/s$/i.test(word)) return word;
  if (/[^aeiou]y$/i.test(word)) return word.slice(0, -1) + "ies";
  return word + "s";
}

type Words = Partial<Pick<Crop, "unit_label" | "unit_label_plural" | "parent_unit_label" | "sub_unit_label">> | null | undefined;

/** One unit: "Greenhouse", "Pivot Block"; "Unit" when nothing is known. */
export function unitWord(crop: Words): string {
  return crop?.unit_label || "Unit";
}

/** Units: the server's plural when it sends one, else the word pluralised. */
export function unitPlural(crop: Words): string {
  return crop?.unit_label_plural || pluralise(unitWord(crop));
}

/** A group of units ("Farm", "Pivot"), or `fallback` when the section's units are not grouped. */
export function parentWord(crop: Words, fallback = "Group"): string {
  return crop?.parent_unit_label || fallback;
}

type Countable = { is_primary?: 0 | 1 | boolean | null; is_group?: 0 | 1 | boolean | null };

const on = (v: unknown) => !!Number(v ?? 0);

/** Whether the rows carry primary units (a unit type is marked primary and this section has such units). */
export function hasPrimary(rows: readonly Countable[]): boolean {
  return rows.some((r) => on(r.is_primary));
}

/** The units a dashboard counts: the primary ones when the section has any, otherwise the leaves (as before
 *  the primary flag), with `isLeaf` saying what a leaf is (default: not a group). */
export function countedUnits<T extends Countable>(rows: readonly T[], isLeaf: (r: T) => boolean = (r) => !on(r.is_group)): T[] {
  return hasPrimary(rows) ? rows.filter((r) => on(r.is_primary)) : rows.filter(isLeaf);
}
