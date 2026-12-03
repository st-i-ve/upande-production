import {
  createContext,
  createElement,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { Apple, Carrot, Leaf, Sprout } from "lucide-react";
import { getBootstrap, type Boot, type Crop } from "@/lib/api";
import { isError } from "@/lib/frappe";
import { sectionLayout } from "@/lib/properties";
import { useRoute, type View } from "@/lib/router";
import { labourTerm, setLabourTerm } from "./labour-term";
import { pluralise, unitPlural } from "./unit-words";

type IconType = React.ComponentType<{ className?: string; style?: React.CSSProperties }>;

/** icon_key (a field on the Production Section) -> lucide icon. Data, not logic: any option that is
 *  not a fruit or a vegetable picture is a leaf. */
export const CROP_ICONS: Record<string, IconType> = {
  leaf: Leaf,
  fruit: Apple,
  vegetables: Carrot,
};
export const FALLBACK_ICON: IconType = Sprout;

export function cropIcon(iconKey: string | null | undefined): IconType {
  if (!iconKey) return FALLBACK_ICON;
  return CROP_ICONS[iconKey] ?? Leaf;
}


/** Does this section run in crop cycles? Reads the section's `uses_crop_cycles` property (some crop
 *  of it has the tick) when the server sends properties, else the Production Section flag; without
 *  either, yes. */
export function cropUsesCycles(
  crop?: (Pick<Crop, "crop_key" | "uses_crop_cycles"> & Partial<Pick<Crop, "properties">>) | null,
): boolean {
  if (!crop) return true;
  const prop = crop.properties?.uses_crop_cycles;
  if (prop != null) return !!Number(prop);
  if (crop.uses_crop_cycles != null) return !!crop.uses_crop_cycles;
  return true;
}

/** A "beds" section runs on the Crop Production screens: greenhouses and beds, stems. The bootstrap
 *  says so with `layout`; an older server with `desk_launcher`, and one without that by its units
 *  (Farm -> Greenhouse|Block -> Bed). */
export function isFlowerCrop(
  crop?: (Pick<Crop, "unit_label"> & Partial<Pick<Crop, "layout" | "desk_launcher" | "parent_unit_label" | "sub_unit_label">>) | null,
): boolean {
  if (!crop) return false;
  return sectionLayout(crop) === "beds";
}

export { pluralise };

/** The label for a view, using the crop's own word for its unit. */
export function viewLabel(
  view: View,
  crop?: (Pick<Crop, "unit_label"> & Partial<Pick<Crop, "unit_label_plural" | "sub_unit_label">>) | null,
): string {
  switch (view) {
    case "overview":
      return "Overview";
    case "blocks":
      return unitPlural(crop);
    case "cycles":
      return "Crop Cycles";
    case "plan":
      return "Weekly Plan";
    case "casual-labourers":
      return labourTerm().plural;
    case "supervisors":
      return "Supervisors";
    case "attendance":
      return "Attendance";
    case "costs":
      return `${crop?.unit_label || "Unit"} Costs`;
    case "establishment":
      return "Setup Costs";
    case "break-even":
      return "Break-even";
    case "forecast":
      return "Forecast";
    case "settings":
      return "Settings";
    case "approvals":
      return "Approvals";
    case "map":
      return "Coverage Map";
    case "outlook":
      return "Season Outlook";
    case "block-forecast":
      return "Block Forecast";
    case "harvest-calendar":
      return "Harvest Calendar";
    case "picking-plan":
      return "Picking Plan";
    case "dry-matter":
      return "Dry Matter";
    case "dry-matter-monitoring":
      return "Dry matter monitoring";
    case "dry-matter-tests":
      return "Dry Matter Tests";
    case "irrigation":
      return "Pivot Irrigation";
    case "grading":
      return "Harvest Grading";
    case "flower-overview":
      return "Overview";
    case "greenhouses":
      // the section's own words: Greenhouses & Beds, Blocks & Beds
      return crop?.sub_unit_label ? `${unitPlural(crop)} & ${pluralise(crop.sub_unit_label)}` : unitPlural(crop);
    case "flower-cycles":
      return "Crop Cycles";
    case "protocols":
      return "Protocols";
    case "cut-stages":
      return "Cut Stages";
    case "plan-form":
      return "Weekly Plan";
    case "harvesting":
      return "Harvesting";
    case "farm-map":
      return "Farm Map";
    case "planting-calendars":
      return "Planting Calendars";
    case "machines":
      return "Machines";
    case "allocations":
      return "Allocations";
    case "scan":
      return "Scan a machine";
    case "silage":
      return "Silage";
    case "bed-work-orders":
      return "Bed Work Orders";
    case "block-changes":
      return "Block Changes";
    case "setup":
      return "Setup";
  }
}

// -- Bootstrap, loaded once --------------------------------------------------

let cache: Promise<Boot | { error: string }> | null = null;

/** One `get_bootstrap` per page load. A failure is not cached, so Retry works. */
export function loadBootstrap(force = false) {
  if (!cache || force) {
    cache = getBootstrap().then((r) => {
      if (isError(r)) cache = null;
      else setLabourTerm((r as Boot).labour_term);
      return r as Boot | { error: string };
    });
  }
  return cache;
}

export type BootState =
  | { status: "loading" }
  | { status: "error"; error: string }
  | { status: "ready"; boot: Boot };

export function useCrops(): BootState & { reload: () => void } {
  const [state, setState] = useState<BootState>({ status: "loading" });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let live = true;
    if (tick > 0) setState({ status: "loading" });
    void loadBootstrap(tick > 0).then((r) => {
      if (!live) return;
      setState(isError(r) ? { status: "error", error: r.error } : { status: "ready", boot: r as Boot });
    });
    return () => {
      live = false;
    };
  }, [tick]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { ...state, reload };
}

// -- The crop the route names -------------------------------------------------

export type CurrentCrop = Crop & { crop: Crop; boot: Boot };

const CropContext = createContext<CurrentCrop | null>(null);

/** Provides the route's crop to every page. Rendered by App once the bootstrap
 *  has loaded and the route names a real crop. */
export function CropProvider({
  crop,
  boot,
  children,
}: {
  crop: Crop;
  boot: Boot;
  children: React.ReactNode;
}) {
  const value = useMemo<CurrentCrop>(() => ({ ...crop, crop, boot }), [crop, boot]);
  // display:contents keeps layout untouched; the variable is the crop's highlight colour.
  const style = { display: "contents", ...(crop.accent_color ? { "--crop-accent": crop.accent_color } : {}) } as React.CSSProperties;
  return createElement(CropContext.Provider, { value }, createElement("div", { style }, children));
}

/** The bootstrap crop object for the route's crop_key (its fields are spread
 *  onto the result and also available as `.crop`), plus `boot`. */
export function useCurrentCrop(): CurrentCrop {
  const v = useContext(CropContext);
  if (!v) throw new Error("useCurrentCrop must be used inside <CropProvider>");
  return v;
}

/** Resolve the route's crop against the bootstrap list; null if it names none. */
export function useRouteCrop(boot: Boot | null): Crop | null {
  const [route] = useRoute();
  if (!boot || !route.crop) return null;
  return boot.crops.find((c) => c.crop_key === route.crop) ?? null;
}
