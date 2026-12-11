/**
 * Cycle expiry: when each running cycle should have ended (production/logic/cycle_expiry.py), so the Cycles page can
 * flag the ones still standing past it. The expected end comes from the first source with data: the protocol's
 * Cutback row, the cycle's expected harvest end, the variety's weeks in ground, its weeks to first harvest + harvest
 * window, or its lifespan from the block's first cycle.
 */

import { useEffect, useState } from "react";
import { call, isError } from "@/lib/frappe";

export type ExpirySource = "cutback" | "harvest_end" | "weeks_in_ground" | "harvest_window" | "lifespan";
export type ExpiryLevel = "ok" | "due_soon" | "overdue";

export interface CycleExpiry {
  cycle: string;
  unit: string;
  variety: string | null;
  protocol?: string | null;
  status?: string;
  /** YYYY-MM-DD, null when `missing`. */
  expected_end: string | null;
  source: ExpirySource | null;
  /** 0 unless overdue. */
  overdue_days: number;
  level: ExpiryLevel;
  /** No source has data: the variety / protocol needs a cycle length. */
  missing: boolean;
  due_for_uprooting?: boolean;
}

export const cycleExpiry = (crop: string, farm?: string | null) =>
  call<{ rows: CycleExpiry[] }>("upande_production.api.production.cycle_expiry", { crop, farm: farm ?? null });

/** {cycle name: row}; empty while loading or on error (the flags are an aid, never a blocker). `stamp` refetches. */
export function useCycleExpiry(crop: string | null | undefined, stamp?: unknown): Map<string, CycleExpiry> {
  const [rows, setRows] = useState<Map<string, CycleExpiry>>(() => new Map());
  useEffect(() => {
    if (!crop) {
      setRows(new Map());
      return;
    }
    let live = true;
    void cycleExpiry(crop).then((r) => {
      if (!live) return;
      const list = !r || isError(r) || !Array.isArray(r.rows) ? [] : r.rows;
      setRows(new Map(list.map((x) => [x.cycle, x])));
    });
    return () => {
      live = false;
    };
  }, [crop, stamp]);
  return rows;
}

/** What ends the cycle, in the farm's words. */
export const SOURCE_WORDS: Record<ExpirySource, string> = {
  cutback: "cutback due",
  harvest_end: "harvest ends",
  weeks_in_ground: "uprooting due",
  harvest_window: "harvest window ends",
  lifespan: "end of life",
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const day = (ymd: string) => new Date(`${ymd.slice(0, 10)}T00:00:00`);

/** "3 days", "3 weeks", "4 months". */
function span(days: number): string {
  const n = Math.abs(days);
  if (n < 14) return `${n} day${n === 1 ? "" : "s"}`;
  if (n < 70) return `${Math.round(n / 7)} weeks`;
  const m = Math.round(n / 30.4);
  return m < 24 ? `${m} months` : `${Math.round(n / 365)} years`;
}

/** "cutback due 12 Dec (3 weeks ago)" / "harvest ends 2 Jan (in 5 days)"; `today` for tests. */
export function expiryPhrase(r: CycleExpiry, today: Date = new Date()): string {
  if (!r.expected_end || !r.source) return "No cycle length set";
  const d = day(r.expected_end);
  const t0 = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const diff = Math.round((d.getTime() - t0.getTime()) / 86400000);
  const when = diff === 0 ? "today" : diff < 0 ? `${span(diff)} ago` : `in ${span(diff)}`;
  const yr = d.getFullYear() !== t0.getFullYear() ? ` ${d.getFullYear()}` : "";
  return `${SOURCE_WORDS[r.source]} ${d.getDate()} ${MONTHS[d.getMonth()]}${yr} (${when})`;
}

/** The badge text: "Overdue · cutback due 12 Dec (3 weeks ago)", "Due soon · …"; null for ok and missing. */
export function expiryLabel(r: CycleExpiry | undefined, today?: Date): string | null {
  if (!r || r.missing) return null;
  if (r.level === "overdue") return `Overdue · ${expiryPhrase(r, today)}`;
  if (r.level === "due_soon") return `Due soon · ${expiryPhrase(r, today)}`;
  return null;
}
