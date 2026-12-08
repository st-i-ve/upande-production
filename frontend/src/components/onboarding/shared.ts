import type { PropertyDef, PropertyValues } from "@/lib/crop-properties-api";
import type { OnboardingCrop, OnboardingData } from "@/lib/onboarding-api";

/** The wizard's steps, in order. Review "Edit" buttons jump to these indexes. */
export const STEPS = ["Crop groups", "Crops", "Properties", "Settings", "Sampling", "Varieties", "Labour & plug-ins"] as const;
export type StepIndex = 0 | 1 | 2 | 3 | 4 | 5 | 6;
export const STEP = { sections: 0, crops: 1, properties: 2, settings: 3, sampling: 4, varieties: 5, plugins: 6 } as const;

export const LAYOUT_LABELS = { fields: "Fields and blocks", beds: "Greenhouses or blocks with beds" } as const;

/** "has_cut_stages" -> "Has cut stages", for a key the catalog does not (yet) list. */
export function prettyKey(key: string): string {
  const s = key.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function labelOf(catalog: PropertyDef[] | null | undefined, key: string): string {
  return catalog?.find((c) => c.key === key)?.label ?? prettyKey(key);
}

/** The ticked keys of a property map, in catalog order when there is one. */
export function tickedKeys(props: PropertyValues | null | undefined, catalog?: PropertyDef[] | null): string[] {
  const on = Object.entries(props ?? {}).filter(([, v]) => !!Number(v)).map(([k]) => k);
  if (!catalog?.length) return on;
  const order = new Map(catalog.map((c, i) => [c.key, i]));
  return on.sort((a, b) => (order.get(a) ?? 999) - (order.get(b) ?? 999));
}

/** The crops placed in any section, each once, in section order. */
export function placedCrops(data: OnboardingData): OnboardingCrop[] {
  const byName = new Map(data.crops.map((c) => [c.name, c]));
  const seen = new Set<string>();
  const out: OnboardingCrop[] = [];
  for (const s of data.sections) {
    for (const n of s.crops) {
      const c = byName.get(n);
      if (c && !seen.has(n)) {
        seen.add(n);
        out.push(c);
      }
    }
  }
  return out;
}

/** True when a crop has a ticked property that unlocks settings (settings live on the crop, never the sub-crop). */
export function hasUnlockedSettings(crop: OnboardingCrop, catalog: PropertyDef[] | null | undefined): boolean {
  if (!catalog?.length) return true;
  const withSettings = new Set(catalog.filter((c) => c.settings.length > 0).map((c) => c.key));
  return tickedKeys(crop.properties).some((k) => withSettings.has(k));
}
