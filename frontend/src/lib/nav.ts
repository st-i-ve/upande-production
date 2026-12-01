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
  SlidersHorizontal,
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
  Settings2,
  Package,
  Puzzle,
} from "lucide-react";
import type { Crop, PluginNavItem } from "@/lib/api";
import { isFlowerCrop, viewLabel } from "@/lib/crops";
import type { View } from "@/lib/router";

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
  settings: SlidersHorizontal,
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
};

/** Machines are farm-wide: every crop's sidebar has them, flower crops included. */
export const MACHINE_VIEWS: View[] = ["machines", "allocations", "scan"];

/** The screens a flower crop has (and only those): the Crop Production ones, ported. */
export const FLOWER_VIEWS: View[] = [
  "flower-overview", "greenhouses", "flower-cycles", "protocols", "cut-stages", "plan-form", "harvesting", "farm-map",
  "planting-calendars", "bed-work-orders", "block-changes",
];

/** The view a crop opens on. */
export function landingView(crop?: Parameters<typeof isFlowerCrop>[0]): View {
  return isFlowerCrop(crop) ? "flower-overview" : "overview";
}

/** Views only some crops have, keyed by view. Everything else is every crop's. */
const ONLY_FOR: Partial<Record<View, string[]>> = {
  outlook: ["avocado"],
  "block-forecast": ["avocado"],
  "harvest-calendar": ["avocado"],
  "picking-plan": ["avocado"],
  "dry-matter": ["avocado"],
  "dry-matter-monitoring": ["avocado"],
  "irrigation": ["fruits-vegetables"],
  "grading": ["fruits-vegetables"],
};

/** Views some crops do not have, keyed by view. */
const NOT_FOR: Partial<Record<View, string[]>> = {};

const GROUPS: { label: string; views: View[] }[] = [
  { label: "Overview", views: ["overview", "approvals"] },
  { label: "Field work", views: ["plan", "map", "supervisors", "casual-labourers", "attendance", "silage"] },
  {
    label: "Field logs",
    views: ["irrigation", "grading"],
  },
  { label: "Blocks", views: ["blocks", "cycles", "costs", "establishment", "break-even"] },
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
];

export function viewAllowed(
  view: View,
  cropKey: string,
  crop?: (Pick<Crop, "dry_matter_testing"> & Partial<Pick<Crop, "desk_launcher" | "unit_label" | "parent_unit_label" | "sub_unit_label" | "grown_for_silage">>) | null,
): boolean {
  // Flower crops have their own screens and none of the others; nobody else has theirs.
  if (MACHINE_VIEWS.includes(view)) return true;
  const flower = isFlowerCrop(crop as Parameters<typeof isFlowerCrop>[0]);
  // Protocol versions waiting for a manager arrive on Approvals for every crop, flowers included.
  if (view === "approvals") return true;
  if (FLOWER_VIEWS.includes(view)) return flower;
  if (flower) return false;
  // Dry matter tests follow the crop's setting; avocado keeps its own Dry Matter page.
  if (view === "dry-matter-tests") return cropKey !== "avocado" && !!Number(crop?.dry_matter_testing);
  // Silage follows the crop's Grown for Silage setting.
  if (view === "silage") return !!Number(crop?.grown_for_silage);
  const only = ONLY_FOR[view];
  if (only && !only.includes(cropKey)) return false;
  return !(NOT_FOR[view] ?? []).includes(cropKey);
}

/** The sidebar for one crop: the app is scoped to a single crop at a time. */
/** Icons a plug-in may name for its entries. */
const PLUGIN_ICONS: Record<string, IconType> = {
  sprout: Sprout, flask: FlaskConical, leaf: Leaf, calendar: CalendarDays, settings: Settings2, package: Package,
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

export function navForCrop(crop: Crop, plugins: PluginNavItem[] = []): NavGroup[] {
  return (isFlowerCrop(crop) ? FLOWER_GROUPS : GROUPS).map((g) => ({
    label: g.label,
    items: g.views
      .filter((v) => viewAllowed(v, crop.crop_key, crop))
      .map((v) => ({ view: v, label: viewLabel(v, crop), icon: ICONS[v] })),
  })).filter((g) => g.items.length > 0).concat(pluginGroups(crop, plugins));
}
