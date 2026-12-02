/**
 * The crop scope applied to a page's rows. The switcher at the top of a section (All · Onion · Potato …)
 * names one crop (a Production Field Crop) or none; pages filter the rows they already have by it.
 * Nothing here knows a crop by name: a row belongs to a crop through its own `field_crop`.
 */

/** Rows of the scoped crop; every row for All (null). A row without a crop shows only under All. */
export function byScope<T extends { field_crop?: string | null }>(rows: readonly T[], scope: string | null | undefined): T[] {
  if (!scope) return [...rows];
  return rows.filter((r) => r.field_crop === scope);
}

/** The switcher shows when a section has two or more crops; with one (or none) pages keep their own picker. */
export const switcherShown = (crops: readonly unknown[] | null | undefined): boolean => (crops?.length ?? 0) >= 2;

/**
 * The crop a page filters by: the switcher's scope when one is chosen, else the page's own crop picker,
 * which only applies while the switcher is hidden (it would duplicate it otherwise).
 */
export function effectiveCrop(scope: string | null | undefined, local: string, switcher: boolean): string {
  if (scope) return scope;
  return switcher ? "" : local;
}

/** A unit as listed (list_units): its current cycle's crop and every running cycle's crop. */
interface UnitLike {
  name: string;
  current_cycle?: string | null;
  field_crop?: string | null;
  cycles?: { name: string; field_crop?: string | null }[];
}

/** Unit name -> the crops growing on it (a block can run several cycles of different crops). */
export function unitCrops(units: readonly UnitLike[]): Map<string, Set<string>> {
  const out = new Map<string, Set<string>>();
  for (const u of units) {
    const set = new Set<string>();
    if (u.field_crop) set.add(u.field_crop);
    for (const c of u.cycles ?? []) if (c.field_crop) set.add(c.field_crop);
    out.set(u.name, set);
  }
  return out;
}

/** Cycle name -> its crop, from the units' running cycles and current cycle. */
export function cycleCrops(units: readonly UnitLike[]): Map<string, string> {
  const out = new Map<string, string>();
  for (const u of units) {
    for (const c of u.cycles ?? []) if (c.field_crop) out.set(c.name, c.field_crop);
    if (u.current_cycle && u.field_crop && !out.has(u.current_cycle)) out.set(u.current_cycle, u.field_crop);
  }
  return out;
}

/** Does a unit grow the scoped crop? Every unit does under All. */
export function unitInScope(u: UnitLike, scope: string | null | undefined): boolean {
  if (!scope) return true;
  return u.field_crop === scope || (u.cycles ?? []).some((c) => c.field_crop === scope);
}

/**
 * Rows keyed by unit (and optionally cycle) narrowed to the scope: a row's cycle decides when its crop is
 * known, else its unit (any crop on it). Rows whose crop cannot be told show only under All.
 */
export function byUnitScope<T extends { unit: string; cycle?: string | null }>(
  rows: readonly T[],
  scope: string | null | undefined,
  units: { byUnit: Map<string, Set<string>>; byCycle?: Map<string, string> },
): T[] {
  if (!scope) return [...rows];
  return rows.filter((r) => {
    const viaCycle = r.cycle ? units.byCycle?.get(r.cycle) : undefined;
    if (viaCycle) return viaCycle === scope;
    return units.byUnit.get(r.unit)?.has(scope) ?? false;
  });
}
