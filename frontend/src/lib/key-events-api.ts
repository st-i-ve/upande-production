/**
 * Key events on crop cycles: the protocol's key weeks, the cutback and the
 * day the next cycle is expected to start, dated per cycle.
 *
 * `status` says how sure the date is:
 *  - actual   on a cycle that has really started (Active / Harvesting)
 *  - assumed  in the past, before the cycle's tracking date: the protocol says
 *             it should have happened, but it was not tracked
 *  - proposed projected for a next cycle that has not started yet
 *
 * The Plan page's week picker and the Cycles timeline both read this; the
 * colours live in index.css as --sd-key-{actual,assumed,proposed}.
 */

import { useEffect, useRef, useState } from "react";
import { call, isError, type Envelope } from "@/lib/frappe";

export type KeyEventKind = "key" | "cutback";
export type KeyEventStatus = "actual" | "assumed" | "proposed";

export interface KeyEvent {
  /** The cycle the event belongs to; for a projected next cycle the Planned successor, or null when none is proposed yet. */
  cycle: string | null;
  unit: string;
  cycle_no: number | null;
  week: number | null;
  operation: string | null;
  operation_name: string | null;
  /** YYYY-MM-DD */
  date: string;
  /** "cutback" for an operation with the Cutback role (it ends an Interval cycle and starts the next). */
  kind: KeyEventKind;
  status: KeyEventStatus;
  /** The protocol key-activity row. */
  row?: string | null;
  /** The plan task's status when one was planned for it. */
  task_status?: string | null;
  /** On the next cycle projected from `from_cycle`'s cutback: no such cycle has started yet. */
  projected?: boolean;
  /** The running cycle a projected event was projected from. */
  from_cycle?: string | null;
}

/** {events} for a section (one farm, or all when farm is empty) between two dates. */
export const cycleKeyEvents = (args: { crop: string; farm?: string | null; frm: string; to: string }) =>
  call<{ events: KeyEvent[] }>("upande_production.api.production.cycle_key_events", {
    crop: args.crop,
    farm: args.farm ?? null,
    frm: args.frm,
    to: args.to,
  });

/** The server's list, or [] for an error or an unexpected shape: the marks are an aid, never a blocker. */
function rowsOf(r: Envelope<{ events: KeyEvent[] }>): KeyEvent[] {
  if (!r || isError(r)) return [];
  const ev = (r as { events?: unknown }).events;
  return Array.isArray(ev) ? (ev as KeyEvent[]) : [];
}

const cache = new Map<string, Promise<KeyEvent[]>>();

/** Fetch once per crop / farm / range; errors resolve to [] (and are not cached, so a retry can succeed). */
export function fetchKeyEvents(crop: string, farm: string | null | undefined, frm: string, to: string, fresh = false): Promise<KeyEvent[]> {
  const key = `${crop}|${farm ?? ""}|${frm}|${to}`;
  if (fresh) cache.delete(key);
  const hit = cache.get(key);
  if (hit) return hit;
  const p = cycleKeyEvents({ crop, farm, frm, to })
    .then((r) => {
      if (isError(r)) cache.delete(key);
      return rowsOf(r);
    })
    .catch(() => {
      cache.delete(key);
      return [] as KeyEvent[];
    });
  cache.set(key, p);
  return p;
}

/** For tests. */
export function clearKeyEventCache() {
  cache.clear();
}

/**
 * Key events for a range; [] while loading, when off (no crop) or on error. A new `stamp` (say, the reloaded
 * cycle list) refetches past the cache.
 */
export function useKeyEvents(
  crop: string | null | undefined,
  farm: string | null | undefined,
  frm: string | null,
  to: string | null,
  stamp?: unknown,
): KeyEvent[] {
  const [events, setEvents] = useState<KeyEvent[]>([]);
  const lastStamp = useRef(stamp);
  useEffect(() => {
    const fresh = lastStamp.current !== stamp;
    lastStamp.current = stamp;
    if (!crop || !frm || !to) {
      setEvents([]);
      return;
    }
    let live = true;
    void fetchKeyEvents(crop, farm, frm, to, fresh).then((rows) => live && setEvents(rows));
    return () => {
      live = false;
    };
  }, [crop, farm, frm, to, stamp]);
  return events;
}

// -- Presentation helpers ------------------------------------------------------

/** Which status a day shows when it has several: what happened beats what is planned beats what is guessed. */
export const STATUS_RANK: Record<KeyEventStatus, number> = { actual: 0, proposed: 1, assumed: 2 };

export const STATUS_LABEL: Record<KeyEventStatus, string> = {
  actual: "Cycle started",
  assumed: "Assumed (before tracking)",
  proposed: "Proposed next cycle",
};

/** The CSS colour for a status (index.css tokens). */
export const statusColour = (s: KeyEventStatus) => `var(--sd-key-${s})`;

export const operationOf = (e: KeyEvent): string =>
  e.kind === "cutback" ? e.operation_name || e.operation || "Cutback" : e.operation_name || e.operation || "Key activity";

/** "Block · Operation · Week N" */
export const eventLine = (e: KeyEvent): string =>
  [e.unit, operationOf(e), e.week != null ? `Week ${e.week}` : null, e.projected ? "next cycle" : null].filter(Boolean).join(" · ");

export interface DayMark {
  status: KeyEventStatus;
  count: number;
  title: string;
}

/** One mark per day: the most relevant status, the count and a tooltip listing every event. */
export function marksByDay(events: KeyEvent[]): Map<string, DayMark> {
  const byDay = new Map<string, KeyEvent[]>();
  for (const e of events) {
    if (!e.date) continue;
    const d = e.date.slice(0, 10);
    const list = byDay.get(d);
    if (list) list.push(e);
    else byDay.set(d, [e]);
  }
  const out = new Map<string, DayMark>();
  for (const [day, list] of byDay) {
    const sorted = [...list].sort((a, b) => STATUS_RANK[a.status] - STATUS_RANK[b.status]);
    out.set(day, { status: sorted[0].status, count: list.length, title: sorted.map(eventLine).join("\n") });
  }
  return out;
}
