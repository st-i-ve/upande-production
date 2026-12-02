import { useCallback, useMemo, useSyncExternalStore } from "react";
import { useCurrentCrop } from "@/lib/crops";
import type { SectionCrop } from "@/lib/properties";

/**
 * The crop scope: which crop of the section the pages show (`#/<crop_key>/<view>?fc=<field crop>`),
 * or All when absent. It lives in the hash query like the Farm / Block filter, so a refresh keeps it,
 * a link shares it, the sidebar carries it from page to page within a section, and it is dropped on
 * a section switch (lib/router.ts carriedQuery).
 */
export const SCOPE_KEY = "fc";

function queryOf(hash: string): URLSearchParams {
  const i = hash.indexOf("?");
  return new URLSearchParams(i < 0 ? "" : hash.slice(i + 1));
}

/** The scope named in a hash, or null (All). Not checked against the section's crops. */
export function parseScope(hash: string): string | null {
  return queryOf(hash || "").get(SCOPE_KEY) || null;
}

/** `hash` with the scope set (or removed for null), other query keys kept. */
export function withScope(hash: string, name: string | null): string {
  const i = hash.indexOf("?");
  const base = i < 0 ? hash : hash.slice(0, i);
  const q = queryOf(hash);
  if (name) q.set(SCOPE_KEY, name);
  else q.delete(SCOPE_KEY);
  const s = q.toString();
  return s ? `${base}?${s}` : base;
}

/** The scope a hash names when it is one of these crops, else null (All). */
export function validScope(hash: string, crops: SectionCrop[] | null | undefined): string | null {
  const name = parseScope(hash);
  return name && (crops ?? []).some((c) => c.name === name) ? name : null;
}

function subscribe(cb: () => void) {
  window.addEventListener("hashchange", cb);
  return () => window.removeEventListener("hashchange", cb);
}
const snapshot = () => window.location.hash;

/** The valid scope of the route's section, for code outside <CropProvider> (App, the sidebar). */
export function useSectionScope(section: { section_crops?: SectionCrop[] } | null | undefined): string | null {
  const hash = useSyncExternalStore(subscribe, snapshot, () => "");
  return validScope(hash, section?.section_crops);
}

/** The section's crops and the one in scope. Must be used inside <CropProvider>. */
export function useCropScope(): {
  fieldCrop: string | null;
  crops: SectionCrop[];
  current: SectionCrop | null;
  setFieldCrop: (name: string | null) => void;
} {
  const section = useCurrentCrop();
  const hash = useSyncExternalStore(subscribe, snapshot, () => "");
  const crops = useMemo(() => section.section_crops ?? [], [section.section_crops]);
  const fieldCrop = validScope(hash, crops);
  const current = fieldCrop ? crops.find((c) => c.name === fieldCrop) ?? null : null;
  // A new history entry, so the back button undoes a switch.
  const setFieldCrop = useCallback((name: string | null) => {
    const h = withScope(window.location.hash || "#/", name);
    if (h !== window.location.hash) window.location.hash = h;
  }, []);
  return { fieldCrop, crops, current, setFieldCrop };
}
