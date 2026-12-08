import { useCallback, useEffect, useState } from "react";
import { filterQuery } from "@/lib/use-farm-block-filter";

/**
 * Hash routing, namespaced by crop: `#/<crop_key>/<view>`.
 *
 * A hash router rather than a history one because the page is served by Frappe
 * at a single route (/production_app); a path router would need a server-side
 * catch-all that does not exist. The crop is a segment of the route (not app
 * state) so a link to "the onion plan" is a link, and the back button undoes a
 * crop switch.
 */

export const VIEWS = [
  // Shared by both layouts; the page drawn is the layout's own (App.tsx PAGES).
  "overview",
  "units",
  "cycles",
  "plan",
  "casual-labourers",
  "supervisors",
  // Casual labour attendance for a day.
  "attendance",
  "costs",
  "forecast",
  "settings",
  // Approvals: the manager signs off supervisor-keyed work before it counts.
  "approvals",
  // Coverage map: units coloured by this week's work done / remaining.
  "map",
  // Tree yield model pages (crops with the tree_yield_model property).
  "outlook",
  "block-forecast",
  "harvest-calendar",
  "picking-plan",
  // Dry matter: tagged-fruit readings and monitoring (method "Tagged fruit"), sample tests (method "Samples").
  "dry-matter",
  "dry-matter-monitoring",
  "dry-matter-tests",
  // Field logs, by crop property.
  "irrigation",
  "grading",
  // Beds layout (greenhouse or block -> bed), ported from the Crop Production desk screens and
  // the Crop Cycle Dashboard block. Same data, same endpoints as the legacy pages.
  "protocols",
  "cut-stages",
  "harvesting",
  "farm-map",
  // Planting calendars, ported from the desk lists.
  "planting-calendars",
  // Machines (farm-wide, every crop's sidebar): the machine list with QR labels, allocations with a
  // map of last positions, and the scan-to-allocate screen a machine's QR code opens.
  "machines",
  "allocations",
  "scan",
  // Silage cycles, their cost per kg and the pit stock (crops marked Grown for Silage).
  "silage",
  // Bed work (uproot / replant jobs) and block rearrangements, with their operations in the record modal.
  "bed-work-orders",
  "block-changes",
  // Setup: the onboarding wizard / review of sections, crops and their properties (reached from
  // Settings; never in the sidebar).
  "setup",
  // Add a crop: the crop setup wizard (any crop group's Setup, the desk workspace's "Add a crop" at #/crop-setup).
  "crop-setup",
] as const;

export type View = (typeof VIEWS)[number];

export const DEFAULT_VIEW: View = "overview";

const KNOWN: ReadonlySet<string> = new Set<string>(VIEWS);

export function isView(v: string): v is View {
  return KNOWN.has(v);
}

/** Views that belong to no crop group: `#/crop-setup` opens on the first crop group (App lands there). */
const TOP_LEVEL: ReadonlySet<string> = new Set<View>(["crop-setup"]);

/** Renamed views: old bookmarks / saved links keep working and are rewritten to the new route. The beds
 *  layout's own view names went when its pages moved onto the shared, function-named views (the page
 *  drawn for a view is the layout's). */
export const LEGACY_VIEWS: Readonly<Record<string, View>> = {
  "value-adders": "casual-labourers",
  blocks: "units",
  greenhouses: "units",
  "flower-overview": "overview",
  "flower-cycles": "cycles",
  "plan-form": "plan",
};

export interface Route {
  /** null when the hash names no crop: the app then picks the first one. */
  crop: string | null;
  view: View;
}

/** `#/<crop group>/plan` -> `{crop, view}`. Anything unreadable degrades
 *  to the default view rather than to an error screen. */
export function parseRoute(hash: string): Route {
  const raw = (hash || "").replace(/^#\/?/, "").split("?")[0];
  const [crop, view] = raw.split("/").filter(Boolean);
  if (crop && !view && TOP_LEVEL.has(crop.toLowerCase())) return { crop: null, view: crop.toLowerCase() as View };
  const lower = (view || "").toLowerCase();
  const v = LEGACY_VIEWS[lower] ?? lower;
  return {
    crop: crop ? decodeURIComponent(crop) : null,
    view: isView(v) ? v : DEFAULT_VIEW,
  };
}

export function routeHash(crop: string, view: View = DEFAULT_VIEW, query = ""): string {
  return `#/${encodeURIComponent(crop)}/${view}${query ? `?${query}` : ""}`;
}

export interface NavigateOptions {
  /** The crop scope (a Production Field Crop of the section) to land with; null shows All.
   *  Left out, the current scope is carried within the section and dropped on a section switch. */
  scope?: string | null;
}

export type Navigate = (crop: string, view?: View, opts?: NavigateOptions) => void;

/** The query to carry into `#/<crop>/<view>`: the farm/block filter and crop scope within the same
 *  section (nothing across a section switch), with an explicit scope put in or taken out. */
export function carriedQuery(crop: string, opts?: NavigateOptions, hash: string = window.location.hash): string {
  const same = parseRoute(hash).crop === crop;
  const q = new URLSearchParams(same ? filterQuery(hash) : "");
  if (opts && "scope" in opts) {
    if (opts.scope) q.set("fc", opts.scope);
    else q.delete("fc");
  }
  return q.toString();
}

export function useRoute(): [Route, Navigate] {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash));

  useEffect(() => {
    // A legacy hash (#/crop/value-adders) is rewritten to its new route without a history entry,
    // keeping its query (filter, scope, search).
    const [path, query = ""] = window.location.hash.replace(/^#\/?/, "").split("?");
    const raw = path.split("/").filter(Boolean);
    const legacy = raw[1] && LEGACY_VIEWS[raw[1].toLowerCase()];
    if (legacy) window.history.replaceState(null, "", routeHash(decodeURIComponent(raw[0]), legacy, query));
  }, []);

  useEffect(() => {
    const onChange = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  const navigate = useCallback((crop: string, view: View = DEFAULT_VIEW, opts?: NavigateOptions) => {
    // the Farm / Block filter and the crop scope are shared by the pages of one section: carried
    // along, dropped on a section switch
    const h = routeHash(crop, view, carriedQuery(crop, opts));
    if (window.location.hash !== h) window.location.hash = h;
  }, []);

  return [route, navigate];
}

/** Rewrite the hash without adding a history entry (used to land on a default). */
export function replaceRoute(crop: string, view: View = DEFAULT_VIEW, query = "") {
  const h = routeHash(crop, view, query);
  if (window.location.hash !== h) {
    window.history.replaceState(null, "", h);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  }
}
