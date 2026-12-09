/**
 * Earned by the work against what was paid (`upande_production.api.labourers.pay_vs_work`): a view only.
 *
 * Pay is made in HR / Work Management. Each operation carries a rate per unit of its work unit (Settings >
 * Activities); a person's work in the period x those rates is what the work warrants ("earned"). Paid is what
 * Work Management paid them for work on the same units done in the same period, matched per person over the whole
 * period by the date the work was done. Pay roles only.
 */
import { call, type Envelope } from "@/lib/frappe";
import type { UomQty } from "@/lib/format";

export interface PayOperation {
  operation: string | null;
  operation_name: string | null;
  qty: number;
  uom: string;
  /** Rate per unit; null: no rate (or work counted in another unit than the rate's). */
  rate: number | null;
  earned: number | null;
}

export type PayStatus = "priced" | "partly_priced" | "no_rate" | "no_work";

export interface PayRow {
  employee: string;
  employee_name: string;
  days: number;
  entries: number;
  qty_by_uom: UomQty[];
  /** qty x rate over the priced work; null when none of the work has a rate. */
  earned: number | null;
  priced_entries: number;
  unpriced_entries: number;
  /** Operation names whose work had no rate. */
  unpriced: string[];
  operations: PayOperation[];
  /** What Work Management paid; null when that cannot be read (no Work Management). */
  paid: number | null;
  /** earned - paid; positive: the work warrants more than was paid. null unless both are known. */
  difference: number | null;
  status: PayStatus;
}

export interface PayUnit {
  name: string;
  label: string;
  farm: string | null;
  is_group: 0 | 1;
  retired: boolean;
}

export interface PayVsWork {
  from_date: string;
  to_date: string;
  paid_available: boolean;
  paid_note: string | null;
  units: PayUnit[];
  farms: string[];
  rows: PayRow[];
  totals: {
    people: number;
    earned: number;
    paid: number | null;
    difference: number | null;
    entries: number;
    unpriced_entries: number;
  };
}

export const payVsWork = (crop: string, from: string, to: string, farm = "", unit = ""): Promise<Envelope<PayVsWork>> =>
  call<PayVsWork>("upande_production.api.labourers.pay_vs_work", { crop, from_date: from, to_date: to, farm, unit });
