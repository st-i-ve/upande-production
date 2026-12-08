/**
 * The words the pages use for land, and which units the dashboards count.
 *
 * A crop group can mix unit types (pivots and blocks, greenhouses and blocks), so no page shows a group-wide
 * word for its land (the bootstrap's unit_label / parent_unit_label / sub_unit_label are not displayed). A
 * page says "Unit" and "Parent unit"; a row shows its own unit_type.
 */

export const UNIT = "Unit";
export const UNITS = "Units";
export const PARENT_UNIT = "Parent unit";
export const PARENT_UNITS = "Parent units";

export function pluralise(word: string): string {
  if (!word) return word;
  if (/s$/i.test(word)) return word;
  if (/[^aeiou]y$/i.test(word)) return word.slice(0, -1) + "ies";
  return word + "s";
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
