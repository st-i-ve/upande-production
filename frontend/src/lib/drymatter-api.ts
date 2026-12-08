/**
 * Client for `upande_production.api.drymatter`: generic dry matter tests for crops with
 * `dry_matter_testing` on (the "Tagged fruit" method keeps `tree-forecast-api`). Resolves to an `Envelope<T>`; check `isError(r)`.
 */

import { call, type Envelope } from "@/lib/frappe";

const PREFIX = "upande_production.api.drymatter.";

export interface DryMatterSample {
  sample_no: number;
  /** Computed by the server for a weights method; as entered for a direct method. */
  dry_matter_pct?: number | null;
  /** Wet (fresh), dry and dish weights in grams: a weights method (oven drying) only. */
  fresh_g?: number | null;
  dry_g?: number | null;
  dish_g?: number | null;
}

/** A method a dry matter test can be recorded with (a Sampling Method of a type recorded in Dry Matter Test). */
export interface DryMatterMethodOption {
  name: string;
  method_name: string;
  sampling_type: string;
  calculation: "Direct value" | "Wet and dry weights" | "Count" | "Measurement";
  result_uom: string | null;
  instrument: string | null;
}

export interface DryMatterTest {
  name: string;
  unit: string;
  cycle?: string | null;
  variety?: string | null;
  test_date: string;
  tested_on?: "Fruit" | "Tuber" | "Bulb" | "Head" | "Leaf" | null;
  /** The cycle's stage on the test date. */
  stage?: string | null;
  avg_pct: number;
  target_pct: number | null;
  ready: 0 | 1 | boolean;
  tested_by?: string | null;
  sampling_method?: string | null;
  calculation?: string | null;
  instrument?: string | null;
  samples: DryMatterSample[];
}

export const listDryMatterTests = (crop: string, unit?: string | null) =>
  call<{ rows: DryMatterTest[] }>(PREFIX + "list_tests", { crop, ...(unit ? { unit } : {}) });

export interface DryMatterTestInput {
  crop: string;
  unit: string;
  test_date: string;
  cycle?: string | null;
  /** Blank: the crop's default dry matter method. */
  sampling_method?: string | null;
  instrument?: string | null;
  samples: DryMatterSample[];
}

export const saveDryMatterTest = (data: DryMatterTestInput): Promise<Envelope<{ name: string; avg_pct: number; ready: boolean }>> =>
  call(PREFIX + "save_test", { data });

/** due: in or past the variety's sampling stage with no test in the retest window; recent: tested inside it;
 *  not_yet: still before the sampling stage. */
export type DueState = "due" | "recent" | "not_yet";

export interface DueRow {
  unit: string;
  cycle: string;
  variety: string | null;
  stage: string | null;
  from_stage: string | null;
  on: string | null;
  target_pct: number | null;
  state: DueState;
  last_test: string | null;
  days_since: number | null;
  last_pct: number | null;
  next_due: string | null;
  /** The block's default method (its variety's crop). */
  sampling_method?: string | null;
}

export interface DueList {
  rows: DueRow[];
  retest_days: number;
  counts: Record<DueState, number>;
}

export const listDryMatterDue = (crop: string) => call<DueList>(PREFIX + "list_due", { crop });

export const listDryMatterMethods = (crop: string) =>
  call<{ methods: DryMatterMethodOption[]; default: string | null }>(PREFIX + "list_methods", { crop });

/** Dry matter % from the wet and dry weights less a dish weight, 2 dp (the server's sampling.weights_pct); null when the
 *  weights are missing or impossible. */
export function weightsPct(wet: number | null, dry: number | null, dish = 0): number | null {
  if (wet == null || dry == null || !Number.isFinite(wet) || !Number.isFinite(dry) || dish < 0) return null;
  const netWet = wet - dish;
  const netDry = dry - dish;
  if (netWet <= 0 || netDry <= 0 || netDry > netWet) return null;
  return Math.round((netDry / netWet) * 10000) / 100;
}
