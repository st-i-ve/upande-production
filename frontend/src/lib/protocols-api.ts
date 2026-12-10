/**
 * Typed wrappers for `upande_production.api.protocols`.
 *
 * A protocol is a family of versions. Draft -> Pending Approval -> Active (the previous Active becomes
 * Superseded); a manager can send a version back to Draft with a note or reject it, and can retire the
 * Active version with a reason (Retired: out of use, history kept) or un-retire it. Only Active
 * versions plan work; running cycles keep the version they started with. Every function resolves to an
 * `Envelope<T>`; check `isError(r)` first.
 */

import { call, type Envelope } from "@/lib/frappe";
import type { Breach } from "@/lib/rules";

const PREFIX = "upande_production.api.protocols.";
const rpc = <T>(name: string, args: Record<string, unknown> = {}): Promise<Envelope<T>> =>
  call<T>(PREFIX + name, args);

export type VersionStatus = "Draft" | "Pending Approval" | "Active" | "Superseded" | "Rejected" | "Retired";

export type ProtocolTable = "key_activities" | "cultural_activities";

/** A key activity: done in a given week of the cycle, in week order. */
export interface KeyActivity {
  operation: string | null;
  /** Week from planting: 1 is the planting week; 0 or less is before planting (0 = the week before). */
  week: number | null;
  /** Week in later cycles, counted from the cutback (cycles after the first). Empty or 0: the same as `week`. */
  later_cycle_week?: number | null;
  repeats: "Every cycle" | "First cycle only";
  planned_qty: number | null;
  description: string | null;
}

/** A cultural activity: repeated at an interval, or done as needed, after an establishment period. */
export interface CulturalActivity {
  operation: string | null;
  schedule: "Interval" | "As needed";
  interval_weeks: number | null;
  /** How many times the activity is done in each week it falls due (1 to 7). Empty counts as 1. */
  times_per_week?: number | null;
  /** Weeks after planting / last harvest. */
  establishment_period_weeks: number | null;
  /** Days before harvest. */
  pre_harvest_interval_days: number | null;
  /** Stop after this many due weeks (each with its times per week); empty repeats until the cycle ends. */
  occurrences?: number | null;
  /** Establishment period in later cycles (from cutback): weeks after the cutback. 0 / empty = the first-cycle value. */
  later_cycle_establishment_weeks?: number | null;
  /** Occurrences in later cycles. 0 / empty = the first-cycle value. */
  later_cycle_occurrences?: number | null;
  /** 1: a 0 in the two later-cycle fields counts (from the cutback week / until the cycle ends). */
  later_cycle_timing?: 0 | 1 | null;
  planned_qty: number | null;
  description: string | null;
}

/** Template values the protocol reads from its variety. */
export interface ProtocolTemplate {
  lifespan_years?: number | null;
  harvest_pattern?: string | null;
  harvest_interval_weeks?: number | null;
  is_flowering?: 0 | 1 | boolean;
  weeks_to_first_flowering?: number | null;
  weeks_flowering_to_harvest?: number | null;
  weeks_to_reflower_after_harvest?: number | null;
  plants_per_m2?: number | null;
  weeks_to_maturity?: number | null;
  flowering_pattern?: "Seasonal" | "Interval" | string | null;
  flowering_interval_weeks?: number | null;
  flowering_seasons?: { season_name: string; start_month: string }[];
  /** What the variety does over its life (Production Variety: flushes, yield and grades). */
  growing_cycle_type?: string | null;
  weeks_in_ground?: number | null;
  establishment_weeks?: number | null;
  total_flushes?: number | null;
  stems_per_plant_life?: number | null;
  stems_per_cut?: number | null;
  field_losses_pct?: number | null;
  harvest_weeks_per_year?: number | null;
  flushes?: { flush_number: number; weeks_after_first_flush: number | null; stems_per_plant: number | null }[];
  grade_mix?: { grade: string; share_pct: number }[];
}

/** One week (or week range, or stage) of the feeding and irrigation programme. */
export interface FeedingRow {
  cycle: "First cycle" | "Later cycles" | string;
  week_from: number | null;
  week_to: number | null;
  stage: string | null;
  ec: number | null;
  ph: number | null;
  irrigation_dry: number | null;
  irrigation_wet: number | null;
  irrigation_unit: string | null;
  base_feeding: string | null;
  foliar: string | null;
  drench_spray: string | null;
  pre_harvest_interval_days: number | null;
}

/** How a farm grows the variety: beds, lighting and harvest split (copied into every new version), and the feeding a plug-in keeps for it. */
export interface ProtocolPractice {
  farm?: string | null;
  net_bed_m2?: number | null;
  plants_per_bed?: number | null;
  lighting_hours_wet?: number | null;
  lighting_hours_dry?: number | null;
  lighting_window?: string | null;
  crop_height_lights_on_cm?: number | null;
  crop_height_lights_off?: string | null;
  harvest_split?: { week: number; share_pct: number }[];
  /** Read-only: the fertigation programme an installed plug-in (crop nutrition) keeps for this section, variety and farm. */
  feeding_programme?: FeedingRow[];
  /** Where that programme is edited, when a plug-in answered. */
  feeding_source?: { label: string; url: string } | null;
}

export interface ProtocolTables {
  key_activities: KeyActivity[];
  cultural_activities: CulturalActivity[];
}

export interface ProtocolVersion extends ProtocolTemplate, ProtocolTables, ProtocolPractice {
  /** Document name; pass to every action. */
  name: string;
  protocol_name: string;
  crop: string;
  item: string | null;
  version: number;
  version_status: VersionStatus;
  protocol_family: string;
  previous_version: string | null;
  submitted_by: string | null;
  submitted_at: string | null;
  approved_by: string | null;
  approved_at: string | null;
  review_note: string | null;
  retired_by?: string | null;
  retired_at?: string | null;
  retire_reason?: string | null;
  variety?: string | null;
}

export interface ProtocolFamily {
  family: string;
  /** The v1 name. */
  label: string;
  crop: string;
  item: string | null;
  /** Name of the Active version, if any. */
  active: string | null;
  has_pending: boolean;
  /** Newest first. */
  versions: ProtocolVersion[];
}

export type ProtocolRow = KeyActivity | CulturalActivity;

export interface StepChange {
  /** Which table the row belongs to. */
  table: ProtocolTable;
  change: "added" | "removed" | "changed";
  operation: string;
  operation_name: string;
  before?: ProtocolRow;
  after?: ProtocolRow;
  changes?: { field: string; before: unknown; after: unknown }[];
}

/** A protocol step that would land in a forbidden stage or window for the variety. */
export interface RuleCheckProblem {
  operation: string;
  operation_name: string;
  repeat: number;
  /** Days from the cycle start (or the step's anchor stage). */
  day: number;
  stage: string | null;
  rule_status: "OK" | "Warn" | "Block";
  breaches: Breach[];
}

export interface ProtocolDiff {
  rule_check?: RuleCheckProblem[];
  name: string;
  previous: string | null;
  fields: { field: string; before: unknown; after: unknown }[];
  /** Row changes of all three tables, each with its `table`. */
  steps: StepChange[];
}

export interface PendingProtocol extends ProtocolVersion {
  submitted_by_name: string | null;
  diff: ProtocolDiff;
}

export const listProtocolFamilies = (crop: string) => rpc<{ families: ProtocolFamily[] }>("list_protocols", { crop });
export const pendingProtocols = (crop?: string | null) =>
  rpc<{ rows: PendingProtocol[] }>("pending_protocols", { crop: crop ?? null });
export const newVersion = (name: string) => rpc<{ name: string; version: number }>("new_version", { name });
export const submitForApproval = (name: string) => rpc<{ name: string }>("submit_for_approval", { name });
/** Managers only. */
export const approveProtocol = (name: string) => rpc<{ name: string }>("approve", { name });
/** Managers only; the note is required. Goes back to Draft. */
export const sendBackProtocol = (name: string, note: string) => rpc<{ name: string }>("send_back", { name, note });
/** Managers only; the note is required. */
export const rejectProtocol = (name: string, note: string) => rpc<{ name: string }>("reject", { name, note });
/** Managers only; the reason is required. Takes the Active version out of use. */
export const retireProtocol = (name: string, reason: string) => rpc<{ name: string }>("retire", { name, reason });
/** Managers only. Puts a Retired version back to Active when no other version is Active. */
export const unretireProtocol = (name: string) => rpc<{ name: string }>("unretire", { name });
export const protocolDiff = (name: string) => rpc<ProtocolDiff>("diff", { name });
/** A new protocol family at version 1 (Draft), optionally copying the activities of an existing version. */
export const createProtocol = (a: {
  crop: string;
  protocol_name: string;
  variety?: string | null;
  copy_from?: string | null;
}) => rpc<{ name: string; version: number; version_status: VersionStatus }>("create_protocol", a);
/** Edit a Draft's item and its three activity tables. */
export const saveProtocolDraft = (data: { name: string; item?: string | null } & Partial<ProtocolTables>) =>
  rpc<{ name: string }>("save_draft", { data });

/** Steps of a version that break an activity rule for its variety. */
export const protocolRuleCheck = (name: string) => rpc<RuleCheckProblem[]>("rule_check", { name });
