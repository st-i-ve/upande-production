import { call, type Envelope } from "@/lib/frappe";

/**
 * Harvest by data entry (upande_production/api/harvest.py): per block, running cycle and day, the number of
 * containers of a crop harvested in containers, or the weighed quantity of any other crop, in total or per picker,
 * optionally for a team. Scanning is a post-harvest app's add-on and is not offered here.
 */
const rpc = <T>(name: string, args: Record<string, unknown> = {}): Promise<Envelope<T>> =>
  call<T>("upande_production.api.harvest." + name, args);

export interface EntryCycle {
  cycle: string;
  label: string;
  item?: string | null;
  variety?: string | null;
  field_crop?: string | null;
  sub_crop?: string | null;
  /** The crop's container UOM (Crate, Bucket, Bunch ...); null when the crop is weighed. */
  container: string | null;
  /** "crates", "bunches"; "weighed" when there is no container. */
  container_label: string;
  content_per_container?: number | null;
  weighed: boolean;
  harvest_uom?: string | null;
}

export interface EntryBlock {
  name: string;
  label: string;
  farm?: string | null;
  /** Running cycles, newest first (the default). */
  cycles: EntryCycle[];
}

export interface EntryTeam {
  name: string;
  team_number: string;
  unit?: string | null;
  members: { employee: string; employee_name?: string | null }[];
}

export interface EntryOptions {
  farms: { name: string; label: string }[];
  blocks: EntryBlock[];
  teams: EntryTeam[];
  pickers: { name: string; employee_name: string }[];
  stores: { name: string; label: string }[];
  default_store: string;
  scanning: boolean;
}

export interface EntryRow {
  harvestor: string;
  containers?: number;
  qty?: number;
}

export interface RecordHarvestInput {
  unit: string;
  cycle?: string | null;
  harvest_date: string;
  /** A total: containers of a container crop, or qty of a weighed one. */
  containers?: number;
  qty?: number;
  harvestor?: string | null;
  team?: string | null;
  /** Per picker instead of a total. */
  rows?: EntryRow[];
  warehouse?: string | null;
}

export interface RecordedHarvest {
  batch: string;
  stock_entry: string;
  production_harvest: string;
  unit: string;
  cycle: string | null;
  harvest_date: string;
  container: string | null;
  containers: number;
  weighed_qty: number;
  estimated_qty: number;
  uom: string;
  warehouse: string;
  work: string[];
}

export interface HarvestRow {
  name: string;
  harvest_date: string;
  unit: string;
  farm?: string | null;
  cycle?: string | null;
  crop_label?: string | null;
  entry_mode: "Entry" | "Scan";
  container?: string | null;
  containers: number;
  qty: number;
  uom?: string | null;
  team?: string | null;
  team_number?: string | null;
  stock_entry?: string | null;
  status?: string | null;
  docstatus: number;
}

export interface HarvestList {
  rows: HarvestRow[];
  totals: { uom: string | null; qty: number }[];
  from_date: string;
  to_date: string;
  scanning: boolean;
}

export const entryOptions = (crop: string, farm?: string, block?: string) =>
  rpc<EntryOptions>("entry_options", { crop, ...(farm ? { farm } : {}), ...(block ? { block } : {}) });

export const recordHarvest = (data: RecordHarvestInput) => rpc<RecordedHarvest>("record_harvest", { data: JSON.stringify(data) });

export const listHarvests = (crop: string, farm?: string, block?: string, fromDate?: string, toDate?: string) =>
  rpc<HarvestList>("list_harvests", {
    crop,
    ...(farm ? { farm } : {}),
    ...(block ? { block } : {}),
    ...(fromDate ? { from_date: fromDate } : {}),
    ...(toDate ? { to_date: toDate } : {}),
  });

/** "12 crates", "1 bunch", "41.5 Kg": what a harvest was. */
export function harvestWhat(r: { container?: string | null; containers: number; qty: number; uom?: string | null }): string {
  if (r.container) {
    const n = r.containers;
    const w = r.container.toLowerCase();
    return `${n} ${n === 1 ? w : /(ch|sh|s|x)$/.test(w) ? `${w}es` : `${w}s`}`;
  }
  return `${Number(r.qty.toFixed(3))} ${r.uom ?? ""}`.trim();
}
