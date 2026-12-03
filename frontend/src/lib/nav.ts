import {
  CalendarCheck,
  ClipboardList,
  CalendarRange,
  ClipboardCheck,
  Coins,
  Droplets,
  Home,
  Scissors,
  Shovel,
  GitMerge,
  ScrollText,
  PackageCheck,
  Landmark,
  TrendingUp,
  Scale,
  Waves,
  Wheat,
  LayoutDashboard,
  LayoutGrid,
  LineChart,
  Map as MapIcon,
  Repeat,
  ScanLine,
  Sunrise,
  Table2,
  Tractor,
  UserRoundCheck,
  UserCog,
  Users,
  Route as RouteIcon,
  Sprout,
  FlaskConical,
  Leaf,
  CalendarDays,
  Settings,
  Package,
  Puzzle,
} from "lucide-react";
import type { Crop, PluginNavItem } from "@/lib/api";
import { viewLabel } from "@/lib/crops";
import {
  candidates,
  hasProp,
  sectionLayout,
  type Candidate,
  type DryMatterMethod,
  type PropertyKey,
  type SectionLayout,
} from "@/lib/properties";
import type { View } from "@/lib/router";
import { unitPlural } from "@/lib/unit-words";

type IconType = React.ComponentType<{ className?: string }>;

export interface NavItem {
  view: View;
  label: string;
  icon: IconType;
  /** Set on a plug-in entry: a link out of this app (full page load), not a view. */
  href?: string;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

const ICONS: Record<View, IconType> = {
  overview: LayoutDashboard,
  approvals: ClipboardCheck,
  plan: CalendarCheck,
  map: MapIcon,
  "casual-labourers": Users,
  supervisors: UserCog,
  attendance: ClipboardList,
  blocks: LayoutGrid,
  cycles: Repeat,
  costs: Coins,
  establishment: Landmark,
  "break-even": TrendingUp,
  forecast: LineChart,
  outlook: Sunrise,
  "block-forecast": Table2,
  "harvest-calendar": CalendarRange,
  "picking-plan": UserRoundCheck,
  "dry-matter": Droplets,
  "dry-matter-monitoring": Droplets,
  "dry-matter-tests": Droplets,
  settings: Settings,
  irrigation: Waves,
  grading: Scale,
  "flower-overview": LayoutDashboard,
  greenhouses: Home,
  "flower-cycles": Repeat,
  protocols: ScrollText,
  "cut-stages": Scissors,
  "plan-form": CalendarCheck,
  harvesting: PackageCheck,
  "farm-map": MapIcon,
  "planting-calendars": CalendarRange,
  machines: Tractor,
  allocations: RouteIcon,
  scan: ScanLine,
  silage: Wheat,
  "bed-work-orders": Shovel,
  "block-changes": GitMerge,
  setup: Settings,
};

/** Machines are farm-wide: every section's sidebar has them, bed sections included. */
export const MACHINE_VIEWS: View[] = ["machines", "allocations", "scan"];

/** The screens a "beds" section (greenhouse -> bed) has besides the shared ones. */
export const FLOWER_VIEWS: View[] = [
  "flower-overview", "greenhouses", "flower-cycles", "protocols", "cut-stages", "plan-form", "harvesting", "farm-map",
  "planting-calendars", "bed-work-orders", "block-changes",
];

/** The view a section opens on. */
export function landingView(section?: Parameters<typeof sectionLayout>[0]): View {
  return sectionLayout(section) === "beds" ? "flower-overview" : "overview";
}

export interface ViewRule {
  /** The section layouts the view belongs to. */
  layouts: SectionLayout[];
  /** Properties that one crop (or sub-crop) of the section must all have. */
  needs?: PropertyKey[];
  /** The dry matter method that same crop must use. */
  dryMatterMethod?: DryMatterMethod;
}

const BOTH: SectionLayout[] = ["fields", "beds"];
const FIELDS: SectionLayout[] = ["fields"];
const BEDS: SectionLayout[] = ["beds"];

/**
 * Which section shows which page. A page shows when the section's layout is one of its layouts and
 * it needs nothing, or some crop of the section has every property it needs. Nothing here knows a
 * crop or a section by name: a new crop gets a page by having the property.
 */
export const VIEW_RULES: Record<View, ViewRule> = {
  // both layouts
  approvals: { layouts: BOTH },
  machines: { layouts: BOTH },
  allocations: { layouts: BOTH },
  scan: { layouts: BOTH },
  setup: { layouts: BOTH },
  // fields, always
  overview: { layouts: FIELDS },
  plan: { layouts: FIELDS },
  map: { layouts: FIELDS },
  supervisors: { layouts: FIELDS },
  "casual-labourers": { layouts: FIELDS },
  attendance: { layouts: FIELDS },
  blocks: { layouts: FIELDS },
  costs: { layouts: FIELDS },
  establishment: { layouts: FIELDS },
  "break-even": { layouts: FIELDS },
  forecast: { layouts: FIELDS },
  // Settings is in every layout: a beds section reaches its Crop properties and the setup wizard here
  settings: { layouts: BOTH },
  // fields, by property
  cycles: { layouts: FIELDS, needs: ["uses_crop_cycles"] },
  silage: { layouts: FIELDS, needs: ["grown_for_silage"] },
  irrigation: { layouts: FIELDS, needs: ["has_irrigation"] },
  grading: { layouts: FIELDS, needs: ["harvest_grading"] },
  outlook: { layouts: FIELDS, needs: ["tree_yield_model"] },
  "block-forecast": { layouts: FIELDS, needs: ["tree_yield_model"] },
  "harvest-calendar": { layouts: FIELDS, needs: ["tree_yield_model"] },
  "picking-plan": { layouts: FIELDS, needs: ["tree_yield_model"] },
  "dry-matter": { layouts: FIELDS, needs: ["dry_matter_testing"], dryMatterMethod: "Tagged fruit" },
  "dry-matter-monitoring": { layouts: FIELDS, needs: ["dry_matter_testing"], dryMatterMethod: "Tagged fruit" },
  "dry-matter-tests": { layouts: FIELDS, needs: ["dry_matter_testing"], dryMatterMethod: "Samples" },
  // beds, always
  "flower-overview": { layouts: BEDS },
  greenhouses: { layouts: BEDS },
  protocols: { layouts: BEDS },
  "plan-form": { layouts: BEDS },
  harvesting: { layouts: BEDS },
  "farm-map": { layouts: BEDS },
  "planting-calendars": { layouts: BEDS },
  "bed-work-orders": { layouts: BEDS },
  "block-changes": { layouts: BEDS },
  // beds, by property
  "flower-cycles": { layouts: BEDS, needs: ["uses_crop_cycles"] },
  "cut-stages": { layouts: BEDS, needs: ["has_cut_stages"] },
};

/** Does one crop (or sub-crop) satisfy the rule? A blank dry matter method reads as "Samples". */
function satisfies(rule: ViewRule, c: Candidate): boolean {
  if (rule.needs && !rule.needs.every((k) => hasProp(c.properties, k))) return false;
  if (rule.dryMatterMethod && (c.dry_matter_method || "Samples") !== rule.dryMatterMethod) return false;
  return true;
}

/** Is `view` one of this section's pages? With a scope (a crop of the section) only that crop counts. */
export function viewAllowed(view: View, section: Crop, scope?: string | null): boolean {
  const rule = VIEW_RULES[view];
  if (!rule) return false;
  if (!rule.layouts.includes(sectionLayout(section))) return false;
  if (!rule.needs?.length && !rule.dryMatterMethod) return true;
  return candidates(section, scope).some((c) => satisfies(rule, c));
}

/** The group headed by the section's word for its units (see navForCrop). */
const UNITS_GROUP = "Blocks";

const GROUPS: { label: string; views: View[] }[] = [
  { label: "Overview", views: ["overview", "approvals"] },
  { label: "Field work", views: ["plan", "map", "supervisors", "casual-labourers", "attendance", "silage"] },
  {
    label: "Field logs",
    views: ["irrigation", "grading"],
  },
  { label: UNITS_GROUP, views: ["blocks", "cycles", "costs", "establishment", "break-even"] },
  {
    label: "Forecast",
    views: ["forecast", "outlook", "block-forecast", "harvest-calendar", "picking-plan", "dry-matter", "dry-matter-monitoring", "dry-matter-tests"],
  },
  { label: "Machines", views: MACHINE_VIEWS },
  { label: "Setup", views: ["settings"] },
];

const FLOWER_GROUPS: { label: string; views: View[] }[] = [
  { label: "Overview", views: ["flower-overview"] },
  { label: "Crop setup", views: ["protocols", "approvals", "cut-stages"] },
  { label: "Planting and beds", views: ["greenhouses", "flower-cycles", "bed-work-orders", "block-changes", "farm-map"] },
  { label: "Planning and harvest", views: ["planting-calendars", "plan-form", "harvesting"] },
  { label: "Machines", views: MACHINE_VIEWS },
  { label: "Setup", views: ["settings"] },
];

/** Views a layout lists only for a user who may manage (a beds section's Settings holds crop setup only). */
const MANAGER_ONLY: Partial<Record<SectionLayout, View[]>> = { beds: ["settings"] };

/** Icons a plug-in may name for its entries. */
const PLUGIN_ICONS: Record<string, IconType> = {
  sprout: Sprout, flask: FlaskConical, leaf: Leaf, calendar: CalendarDays, settings: Settings, package: Package,
  droplets: Droplets, clipboard: ClipboardList, chart: LineChart, map: MapIcon, users: Users,
};

/** The plug-in apps' groups for this section: installed apps only, entries the user may read (the server
 *  filters both), and only on the sections a plug-in is switched on for. */
export function pluginGroups(crop: Crop, plugins: PluginNavItem[] = []): NavGroup[] {
  const groups = new Map<string, NavItem[]>();
  for (const p of plugins) {
    if (p.sections && !p.sections.includes(crop.name)) continue;
    const href = p.url.replaceAll("{crop_key}", encodeURIComponent(crop.crop_key)).replaceAll("{section}", encodeURIComponent(crop.name));
    const items = groups.get(p.group) ?? [];
    items.push({ view: `plugin:${p.group}:${p.label}` as View, label: p.label, icon: PLUGIN_ICONS[p.icon] ?? Puzzle, href });
    groups.set(p.group, items);
  }
  return [...groups].map(([label, items]) => ({ label, items }));
}

/** The sidebar for one section (the app shows one section at a time), narrowed to one crop of it
 *  when a scope is given. "setup" is never listed: it is reached from Settings, which a beds section
 *  lists for managers only (`canManage`). */
export function navForCrop(
  crop: Crop,
  plugins: PluginNavItem[] = [],
  scope: string | null = null,
  opts: { canManage?: boolean } = {},
): NavGroup[] {
  const layout = sectionLayout(crop);
  const hidden = opts.canManage ? [] : (MANAGER_ONLY[layout] ?? []);
  return (layout === "beds" ? FLOWER_GROUPS : GROUPS).map((g) => ({
    // the units group is headed with the section's own word for its units (Blocks, Greenhouses, Ponds)
    label: g.label === UNITS_GROUP ? unitPlural(crop) : g.label,
    items: g.views
      .filter((v) => !hidden.includes(v) && viewAllowed(v, crop, scope))
      .map((v) => ({ view: v, label: viewLabel(v, crop), icon: ICONS[v] })),
  })).filter((g) => g.items.length > 0).concat(pluginGroups(crop, plugins));
}
