/**
 * Typed wrappers for every endpoint in `upande_production.api.production`.
 *
 * The shapes below are the contract written in the plan (Task 4). Every
 * function resolves to an `Envelope<T>`: the data, or `{error}` written for a
 * farm user. Nothing here throws; check `isError(r)` first.
 *
 * Money fields that are still masked are `null` when the caller lacks pay
 * visibility (`boot.can_see_pay`), so they are typed nullable. Production keeps
 * no labour rates or pay (Work Management does): labour is shown as work and
 * person-days, never as money.
 */

import type { Bands } from "@/lib/bands";
import { call, type Envelope } from "@/lib/frappe";
import type { UomQty } from "@/lib/format";
import type { LabourTerm } from "./labour-term";
import type { DryMatterMethod, PropertyFlags, SectionCrop, SectionLayout } from "@/lib/properties";

const PREFIX = "upande_production.api.production.";
const rpc = <T>(name: string, args: Record<string, unknown> = {}): Promise<Envelope<T>> =>
  call<T>(PREFIX + name, args);

export type Money = number | null;
export type Row = Record<string, unknown>;

// -- Bootstrap ---------------------------------------------------------------

export interface Crop {
  name: string;
  crop_key: string;
  accent_color: string;
  icon_key: string;
  /** What one unit is called. The server takes it from the section's primary units (Production Unit Type >
   *  Primary production unit), falling back to the section's typed label, then "Unit". */
  unit_label: string;
  parent_unit_label: string;
  sub_unit_label: string;
  /** The plural of unit_label (Greenhouses, Pivot Blocks); older servers do not send it. */
  unit_label_plural?: string | null;
  /** The primary unit type the words came from, null when no type is marked primary for this section. */
  primary_unit_type?: string | null;
  yield_uom: string;
  /** 0 for a section whose blocks do not run in crop cycles. */
  uses_crop_cycles?: number | boolean;
  /** "Production App" (default) or "Crop Production desk" (beds layout). */
  desk_launcher?: string | null;
  /** Dry matter tests are switched on for this crop ("Tagged fruit" keeps its own pages). */
  dry_matter_testing?: number | boolean;
  dry_matter_on?: "Fruit" | "Tuber" | "Bulb" | "Head" | "Leaf" | null;
  dry_matter_target_pct?: number | null;
  /** Grown for silage: the crop has the Silage page. */
  grown_for_silage?: number | boolean;
  /** The farms this crop has blocks on; pages default to the first. */
  farms?: string[];
  /** The named crops inside this section (Cabbage, Maize ... in Fruits & Vegetables); empty for the others. */
  field_crops?: FieldCropOption[];
  has_field_crops?: number | boolean;
  /** "beds" (greenhouse -> bed screens) or "fields"; older servers leave it out (read desk_launcher). */
  layout?: SectionLayout;
  /** The section's properties: any of its crops (or sub-crops) has the property. */
  properties?: PropertyFlags;
  dry_matter_method?: DryMatterMethod | null;
  /** The crops placed in this section ("Crops in this section"), with their own properties. */
  section_crops?: SectionCrop[];
}

export interface FieldCropOption {
  name: string;
  crop_name: string;
  crop_group?: string | null;
  sub_crops?: { name: string; harvest_uom: string }[];
  product: string | null;
  harvest_uom: string;
  color: string | null;
  enabled: 0 | 1 | boolean;
}

/** One line of a section's harvest or forecast: a Field Crop in its own unit. */
export interface CropQty {
  field_crop: string | null;
  sub_crop?: string | null;
  uom: string | null;
  qty: number;
}

export interface Boot {
  crops: Crop[];
  farms: string[];
  can_see_pay: boolean;
  can_plan: boolean;
  can_manage: boolean;
  /** May change a task's date, postpone or delete it (Production Plan Editor). */
  can_reschedule?: boolean;
  /** May add a progress log (create on Task Progress Log); false for viewers. */
  can_log_progress?: boolean;
  /** Approves plan tasks and work (Production Manager); false for assistants and plain supervisors. */
  is_manager?: boolean;
  /** Assistant manager: plans tasks that wait for a manager, and checks work before it is approved. */
  is_assistant_manager?: boolean;
  /** May read cycle change requests (hidden Approvals tab otherwise). */
  can_read_cycle_requests?: boolean;
  /** The farm's word for its casual workers (Upande Production Settings > Labour Term). */
  labour_term?: LabourTerm;
  /** Sidebar entries from installed plug-in apps (e.g. UpandeCNP), already filtered by permission. */
  plugin_nav?: PluginNavItem[];
  /** First-run setup: needed = a manager on a site with no section yet. */
  onboarding?: { needed: boolean; completed: boolean };
}

/** One sidebar entry a plug-in app adds (its hooks.py `production_nav`). */
export interface PluginNavItem {
  group: string;
  label: string;
  /** A lucide icon name the plug-in asks for; unknown names get a puzzle piece. */
  icon: string;
  /** Where it goes; may hold {crop_key} and {section}. A full page load: it leaves this app. */
  url: string;
  /** The sections it shows on; null = every section. */
  sections: string[] | null;
}

export const getBootstrap = () => rpc<Boot>("get_bootstrap");

// -- Overview ----------------------------------------------------------------

export interface OverviewTiles {
  active_cycles: number;
  tasks_total: number;
  tasks_done: number;
  done_pct: number;
  deviations: number;
  /** Person-days (distinct person and day) of approved work this month. */
  person_days_mtd: number;
  /** What Work Management paid for this work (its paid person-days, read from WM; production sets no rate). null when WM is not installed or the viewer may not see pay. */
  labour_paid_mtd?: number | null;
  forecast_next4: number;
  committed_next4: number;
  harvest_qty_season: number;
}

export interface OverviewBlock {
  unit: string;
  unit_type: string;
  parent: string | null;
  is_group?: 0 | 1 | boolean;
  /** 1 when the unit's type is a primary production unit (the units the dashboards count). */
  is_primary?: 0 | 1 | boolean;
  area_ha: number;
  cycle: string | null;
  item: string | null;
  tasks_open: number;
  /** Person-days of approved work this season. */
  person_days_season: number;
  /** What Work Management paid for this work (its paid person-days, read from WM; production sets no rate). null when WM is not installed or the viewer may not see pay. */
  labour_paid_season?: number | null;
  harvest_qty_season: number;
  field_crop?: string | null;
  sub_crop?: string | null;
  variety?: string | null;
}

export interface Overview {
  tiles: OverviewTiles;
  blocks: OverviewBlock[];
  /** The season's harvest, one line per Field Crop and unit (empty ones for sections without field crops are not split). */
  harvest_by_crop?: (CropQty & { value: number })[];
  field_crops?: Record<string, { uom: string; color: string | null }>;
}

export const getOverview = (crop: string) => rpc<Overview>("get_overview", { crop });

// -- Units -------------------------------------------------------------------

export interface UnitRow {
  name: string;
  unit_type: string;
  parent: string | null;
  is_group: 0 | 1 | boolean;
  /** 1 when the unit's type is a primary production unit (the units the dashboards count). */
  is_primary?: 0 | 1 | boolean;
  area_ha: number;
  plant_count: number;
  cost_center: string | null;
  status: string;
  /** Set when the block was cleared (get_unit sends it; list_units does not yet). */
  cleared_on?: string | null;
  current_cycle: string | null;
  item: string | null;
  has_geojson: 0 | 1 | boolean;
  /** Variety and growth stage of the current cycle. */
  variety?: string | null;
  field_crop?: string | null;
  sub_crop?: string | null;
  current_stage?: string | null;
  /** Latest dry matter test; null when none (or the crop does not test). */
  dry_matter?: DryMatterLatest | null;
  /** Plants replaced by gap filling (approved work, uom Plant). */
  plants_replaced?: number;
  /** Off-protocol flags of the unit's current cycle. */
  flags?: string[];
  /** Every Active / Harvesting cycle on the unit (several can run at once), oldest first. */
  cycles?: RunningCycle[];
}

export interface RunningCycle {
  name: string;
  unit: string;
  item: string | null;
  variety: string | null;
  field_crop?: string | null;
  sub_crop?: string | null;
  current_stage: string | null;
  status: string;
  start_date: string;
  area_ha: number | null;
  plant_count: number | null;
  existing_cycle?: 0 | 1 | boolean;
  planting_date?: string | null;
  juvenile?: 0 | 1 | boolean;
  flags?: string[];
}

export interface DryMatterLatest {
  pct: number;
  target: number | null;
  ready: boolean;
  date: string | null;
}

export const listUnits = (crop: string) => rpc<{ units: UnitRow[] }>("list_units", { crop });

export interface UnitDetail extends Omit<UnitRow, "has_geojson"> {
  geojson: string | null;
  [field: string]: unknown;
}

export interface Unit {
  unit: UnitDetail;
  cycles: Cycle[];
  /** At most 20 entries. */
  recent_work: Row[];
  /** What installed plug-in apps (crop nutrition, crop protection) recorded here, newest first. */
  plugin_activity?: PluginActivity[];
  /** Typed season totals beside the recorded picks (picks win; the typed total is the fallback). */
  season_totals?: SeasonTotals;
}

/** One unit and season: a typed total beside the recorded picks (logic/season_totals.py). */
export interface SeasonTotalRow {
  unit: string;
  unit_name: string;
  crop: string | null;
  farm: string | null;
  status: string | null;
  year: number | null;
  season_part: "Year" | "Early" | "Late" | string;
  /** "2026 early crop", "Season not dated" */
  season: string;
  typed_kg: number;
  typed_sources: { source: string; record: string | null; kg: number }[];
  picks_kg: number;
  picks: number;
  /** Picks keyed as several days in one row: still counted, only reported. */
  mis_keyed_kg: number;
  /** What the numbers use: the picks when there are any, else the typed total. */
  used_kg: number;
  used_basis: "picks" | "typed" | null;
  /** Picks minus typed; null with no picks. */
  diff_kg: number | null;
  diff_pct: number | null;
  flagged: boolean;
}

export interface SeasonTotals {
  tolerance_pct: number;
  rows: SeasonTotalRow[];
  flagged: number;
  typed_only: number;
}

export const seasonDiscrepancies = (crop: string, farm?: string) =>
  rpc<SeasonTotals>("season_discrepancies", { crop, farm });

export interface PluginActivity {
  date: string;
  title: string;
  detail: string | null;
  /** the plug-in's name, e.g. "Crop Nutrition" */
  source: string | null;
  /** where the record opens in the plug-in's own app */
  url: string | null;
}

export const getUnit = (name: string) => rpc<Unit>("get_unit", { name });

// -- Cycles ------------------------------------------------------------------

/** How a cycle runs, from its variety's harvest pattern (the old cycle type is no longer shown). */
export function harvestPatternLabel(pattern?: string | null): string {
  if (pattern === "Continuous") return "Continuous until removal";
  if (pattern === "Interval") return "Interval";
  if (pattern === "Once") return "Seasonal";
  return "—";
}

export interface Cycle {
  name: string;
  title: string;
  unit: string;
  item: string | null;
  cycle_type: string;
  start_date: string;
  expected_harvest_start: string | null;
  expected_harvest_end: string | null;
  harvest_pattern?: string | null;
  protocol: string | null;
  status: string;
  area_ha: number;
  previous_cycle: string | null;
  cycle_no?: number;
  expected_flowering_date?: string | null;
  /** Seasonal varieties: the season this cycle flowers in. */
  flowering_season?: string | null;
  /** Expected harvest falls before the block reaches maturity: no yield is projected. */
  juvenile?: 0 | 1 | boolean;
  actual_flowering_date?: string | null;
  actual_harvest_start?: string | null;
  actual_harvest_end?: string | null;
  /** Off-protocol flags, e.g. "Block A flowered 3 weeks late". */
  flags?: string[];
  due_for_uprooting?: 0 | 1 | boolean;
  proposed_next_cycle?: string | null;
  variety?: string | null;
  field_crop?: string | null;
  sub_crop?: string | null;
  current_stage?: string | null;
  plant_count?: number | null;
  /** An existing cycle, entered while already in production: tasks are planned from today. */
  existing_cycle?: 0 | 1 | boolean;
  planting_date?: string | null;
  last_harvest_date?: string | null;
  /** Last season's yield, kg per year. */
  last_season_yield_kg?: number | null;
  /** The variety's stages with real dates (actuals applied). */
  stage_bands?: StageBand[];
  /** A change (or deletion) waiting for a manager. */
  pending_request?: import("./cycle-setup-api").PendingRequest | null;
}

export interface StageBand {
  stage: string;
  start: string;
  /** Exclusive: the day the next stage begins. */
  end: string;
  is_harvest: 0 | 1 | boolean;
  /** A recorded actual date moved this stage. */
  actual: boolean;
}

export const listCycles = (crop: string, unit?: string | null, status?: string | null) =>
  rpc<{ cycles: Cycle[] }>("list_cycles", { crop, unit: unit ?? null, status: status ?? null });

/** A protocol key activity of a cycle on the calendar (production/logic/key_events.py). */
export interface KeyEvent {
  /** The cycle it belongs to; a projected next cycle that is not made yet has none. */
  cycle: string | null;
  unit: string | null;
  cycle_no: number;
  week: number;
  operation: string;
  operation_name: string;
  date: string;
  /** "cutback" ends an Interval cycle and starts the next. */
  kind: "key" | "cutback";
  /** actual: a started cycle; assumed: before the cycle's data starts (not tracked); proposed: not started yet. */
  status: "actual" | "assumed" | "proposed";
  row: string;
  /** The plan task's status when one was planned. */
  task_status: string | null;
  /** Projected for the next cycle from this one's cutback. */
  projected: boolean;
  from_cycle: string | null;
}

export interface NextCycle {
  date: string | null;
  /** started: the next cycle runs; cutback: expected at the protocol's cutback; proposed: a Planned next cycle; harvest end: the expected end of harvest. */
  source: "started" | "cutback" | "proposed" | "harvest end";
  name: string | null;
  status: string | null;
}

/** Where a cycle is, what is next and when the next cycle starts. */
export interface CycleOutlook {
  cycle: string;
  status: string;
  week_now: number | null;
  pattern: string;
  events: KeyEvent[];
  next_events: KeyEvent[];
  next_event: KeyEvent | null;
  cutback: KeyEvent | null;
  next_cycle: NextCycle | null;
  /** The protocol's cutback task, once done, starts the next cycle by itself. */
  auto_advance: boolean;
  /** A running repeat-harvest (Interval) cycle: it can be cut back. */
  can_cut_back: boolean;
}

export const cycleOutlook = (cycle: string) => rpc<CycleOutlook>("cycle_outlook", { cycle });

export const cycleKeyEvents = (crop: string, farm?: string | null, frm?: string | null, to?: string | null) =>
  rpc<{ events: KeyEvent[] }>("cycle_key_events", { crop, farm: farm ?? null, frm: frm ?? null, to: to ?? null });

/** Inserts, or updates when `data.name` is set. */
export const saveCycle = (data: Partial<Cycle> & Row) =>
  rpc<{ name: string; proposed_next_cycle?: string | null }>("save_cycle", { data });

export interface CycleFlagRow {
  cycle: string;
  unit: string;
  variety: string | null;
  flags: string[];
}

export const cycleFlags = (crop: string) => rpc<{ rows: CycleFlagRow[] }>("cycle_flags", { crop });

// -- Weekly plan -------------------------------------------------------------

export interface WorkEntry {
  name: string;
  employee: string;
  employee_name: string;
  qty: number;
  uom?: string | null;
  /** The person's daily target for this operation, their total that day and whether it was met. */
  target?: number | null;
  target_uom?: string | null;
  day_qty?: number;
  target_met?: boolean | null;
  /** Pending / Sent Back drafts are listed but do not count until a manager approves them. */
  approval_status?: "Pending" | "Approved" | "Sent Back";
  review_note?: string | null;
}

export type RuleStatus = "OK" | "Warn" | "Block";

export interface PlanTask {
  /** Absent on a row that has not been saved yet. */
  name?: string;
  unit: string;
  cycle: string | null;
  operation: string;
  operation_name: string;
  planned_qty: number;
  /** Approved quantity only. */
  done_qty: number;
  /** Keyed by the supervisor, awaiting manager approval. */
  pending_qty?: number;
  uom: string | null;
  /** The operation's default daily target (a yardstick only). */
  daily_target?: number | null;
  target_uom?: string | null;
  due_date: string;
  supervisor: string | null;
  supervisor_name: string | null;
  status: string;
  deviation: string | null;
  protocol_ref: string | null;
  note: string | null;
  /** The operation's colour (Field Operation.color), for the activity dot. */
  color?: string | null;
  /** Activity rule flag: OK, Warn (allowed with a reason) or Block. */
  rule_status?: RuleStatus | null;
  rule_notes?: string | null;
  override_reason?: string | null;
  /** The cycle's crop and variety; `crop_label` reads "Cabbage (Gloria F1)". */
  field_crop?: string | null;
  sub_crop?: string | null;
  variety?: string | null;
  crop_label?: string | null;
  work: WorkEntry[];
  original_due_date?: string | null;
  postpone_count?: number;
  postpone_reason?: string | null;
  postponed_by?: string | null;
  postponed_on?: string | null;
  /** 1 while an assistant manager's task waits for a manager to approve and forward it. */
  awaiting_approval?: 0 | 1;
  /** 1 on a task generated for a week already past (or before its cycle's schedule-from date): read only. */
  past_planned?: 0 | 1;
  /** From a protocol key activity (its protocol_ref ends ":k"), computed by the server. */
  is_key?: boolean;
  assigned_by?: string | null;
  forwarded_by?: string | null;
  forwarded_on?: string | null;
  /** Date of the newest progress log on this task. */
  last_progress_on?: string | null;
  /** Work Management's side of the task (read only; set while labour is connected to WM). */
  wm_planner?: string | null;
  /** How the last send went: created | updated | unchanged | refused | error. */
  wm_delivery_status?: "created" | "updated" | "unchanged" | "refused" | "error" | "" | null;
  wm_delivery_message?: string | null;
  wm_state?: string | null;
  wm_fulfilled_qty?: number | null;
  wm_confirmed_qty?: number | null;
  wm_person_days?: number | null;
  wm_synced_on?: string | null;
  /** Set to 1 on a row passed to `savePlanTasks` to delete it. */
  _delete?: 1;
}

/** Managers only. Approves awaiting tasks (all of the plan's when `tasks` is omitted) and hands them to the supervisors. */
export const forwardPlanTasks = (plan: string, tasks?: string[]) =>
  rpc<{ forwarded: string[] }>("forward_plan_tasks", { plan, tasks: tasks ?? null });

export interface ProgressLog {
  name: string;
  plan: string;
  task: string;
  log_date: string;
  logged_at: string;
  logged_by: string;
  logged_by_name: string | null;
  qty: number;
  uom: string | null;
  notes: string | null;
  attachments: Array<{ file_url: string; file_name: string; is_image: 0 | 1 | boolean }>;
}

/** A progress log on a task: notes, quantity done, and private file URLs (upload them first). Any number a day. */
export const logTaskProgress = (plan: string, task: string, notes: string, qty: number | null, files: string[]) =>
  rpc<ProgressLog>("log_task_progress", { plan, task, notes, qty, files });

/** A task's progress logs, newest first. */
export const listTaskProgress = (plan: string, task: string) => rpc<ProgressLog[]>("list_task_progress", { plan, task });

export interface Plan {
  plan: string | null;
  week_start: string;
  week_end: string;
  tasks: PlanTask[];
}

export const getPlan = (crop: string, farm: string, year: number, week: number) =>
  rpc<Plan>("get_plan", { crop, farm, year, week });

/** Upserts rows by `name`; rows without a name are appended; only rows with `_delete: 1` are removed. */
export const savePlanTasks = (
  crop: string,
  farm: string,
  year: number,
  week: number,
  tasks: Array<Partial<PlanTask> & Row>,
  overrideReason?: string | null,
) => rpc<{ name: string }>("save_plan_tasks", { crop, farm, year, week, tasks, override_reason: overrideReason ?? null });

/** Move a task to another day of its own week. */
export const movePlanTask = (plan: string, task: string, newDate: string, overrideReason?: string | null) =>
  rpc<{ plan: string; task: string }>("move_plan_task", { plan, task, new_date: newDate, override_reason: overrideReason ?? null });

/** Push a task to a later date (into another week splits it when work exists). */
export const postponePlanTask = (
  plan: string,
  task: string,
  newDate: string,
  reason: string,
  overrideReason?: string | null,
) =>
  rpc<{ plan: string; task: string; split: boolean }>("postpone_plan_task", {
    plan,
    task,
    new_date: newDate,
    reason,
    override_reason: overrideReason ?? null,
  });

export const deletePlanTask = (plan: string, task: string, reason: string) =>
  rpc<{ deleted: string }>("delete_plan_task", { plan, task, reason });

/** A protocol step the activity rules refused to plan (Block). */
export interface SkippedStep {
  protocol_ref: string;
  unit: string;
  cycle: string;
  operation: string;
  due_date: string;
  message: string;
}

export const generatePlanWeek = (crop: string, farm: string, year: number, week: number) =>
  rpc<{ name: string; created: number; skipped?: SkippedStep[]; past_week?: boolean }>("generate_plan_week", { crop, farm, year, week });

// -- Weekly supervisor plan -----------------------------------------------------

export interface SupervisorBlock {
  name: string;
  unit_name: string | null;
  area_ha: number | null;
  farm: string | null;
}

export interface SupervisorCandidate {
  name: string;
  employee_name: string;
  user: string | null;
  /** "Inactive" for an assigned supervisor who is no longer active. */
  status?: string | null;
}

/** One entry of a supervisor dropdown (get_supervisor_options). */
export interface SupervisorOption {
  /** Employee id. */
  name: string;
  employee_name: string;
  user: string | null;
  image?: string | null;
  phone?: string | null;
  farm?: string | null;
  active?: number | boolean;
  status?: string | null;
}

/** Active supervisors for a dropdown; `current` (an Employee id) is kept in the list even when it is an old value. */
export const getSupervisorOptions = (crop?: string | null, current?: string | null) =>
  rpc<SupervisorOption[]>("get_supervisor_options", { crop: crop || null, current: current || null });

export interface SupervisorAssignment {
  name: string;
  unit: string;
  /** Blank = the block's overseer; otherwise the Field Operation category the supervisor is shared under. */
  category?: string;
  supervisor: string;
  supervisor_name: string | null;
}

export interface SupervisorWarning {
  unit: string;
  supervisor: string;
  supervisor_name: string | null;
  message: string;
}

export interface SupervisorPlan {
  week_start: string;
  week_end: string;
  /** Managers may change it; everyone else reads. */
  can_edit: boolean;
  units: SupervisorBlock[];
  supervisors: SupervisorCandidate[];
  assignments: SupervisorAssignment[];
  last_week: SupervisorAssignment[];
  last_week_label: { year: number; week: number };
  /** Approved leave over the week (a warning, never a block). */
  warnings: SupervisorWarning[];
  /** After a save: how many plan tasks took the new supervisor. */
  tasks_updated?: number;
  saved?: number;
  copied?: number;
}

export const getSupervisorPlan = (crop: string, farm: string, year: number, week: number) =>
  rpc<SupervisorPlan>("get_supervisor_plan", { crop, farm, year, week });

/** Replaces the week's assignments ([{unit, supervisor, category}], blank category = overseer, row order = sharing order); the week's plan tasks follow. */
export const saveSupervisorPlan = (
  crop: string,
  farm: string,
  year: number,
  week: number,
  assignments: Array<{ unit: string; supervisor: string; category: string }>,
) => rpc<SupervisorPlan>("save_supervisor_plan", { crop, farm, year, week, assignments });

/** Copies last week's assignments into this week when it has none. */
export const copySupervisorPlan = (crop: string, farm: string, year: number, week: number) =>
  rpc<SupervisorPlan>("copy_supervisor_plan", { crop, farm, year, week });

export interface WorkInput {
  employee: string;
  qty?: number;
  [field: string]: unknown;
}

export const recordTaskWork = (
  plan: string,
  task: string,
  status: string,
  entries: WorkInput[],
  note = "",
  workDate: string | null = null,
  overrideReason: string | null = null,
) =>
  rpc<{ task: PlanTask; work: string[] }>("record_task_work", {
    plan,
    task,
    status,
    entries,
    note,
    work_date: workDate,
    override_reason: overrideReason,
  });

// -- Casual Labourers ------------------------------------------------------------

export interface CasualLabourer {
  name: string;
  employee_name: string;
  image: string | null;
  /** Per-person daily target overrides: operation -> target. */
  targets?: Record<string, { target: number; uom: string | null }>;
}

export const listCasualLabourers = () => rpc<{ people: CasualLabourer[] }>("list_casual_labourers");

export type GroupBy = "employee" | "day" | "unit";

export interface CasualLabourerSummaryRow {
  key: string;
  label: string;
  /** Quantity per unit of measure; never added across UOMs. */
  qty_by_uom: UomQty[];
  /** Distinct days with approved work. */
  days: number;
  entries: number;
}

export const casualLabourerSummary = (
  crop: string,
  fromDate: string,
  toDate: string,
  groupBy: GroupBy,
) =>
  rpc<{ rows: CasualLabourerSummaryRow[]; total_qty_by_uom: UomQty[] }>("casual_labourer_summary", {
    crop,
    from_date: fromDate,
    to_date: toDate,
    group_by: groupBy,
  });

// -- Costs, deviations, forecast ---------------------------------------------

export interface BlockCostRow {
  unit: string;
  unit_type: string;
  parent: string | null;
  is_group: 0 | 1 | boolean;
  is_primary?: 0 | 1 | boolean;
  area_ha: number;
  /** Person-days of approved work (not money). */
  person_days: number;
  /** What Work Management paid for this work (its paid person-days, read from WM; production sets no rate). null when WM is not installed or the viewer may not see pay. */
  labour_paid?: number | null;
  inputs: number;
  /** Inputs plus the labour Work Management paid (for a pay viewer). */
  total_cost: number;
  cost_per_ha: number;
  harvest_qty: number;
  revenue: number;
  margin: number;
}

export const blockCosts = (crop: string, fromDate: string, toDate: string) =>
  rpc<{ rows: BlockCostRow[] }>("block_costs", { crop, from_date: fromDate, to_date: toDate });

export type DeviationKind = "Late" | "Partial" | "Skipped" | "Unplanned" | "Missed";

export interface DeviationRow {
  kind: DeviationKind;
  unit: string;
  operation_name: string;
  due_date: string;
  plan: string | null;
  detail: string;
}

export const deviations = (crop: string, fromDate: string, toDate: string) =>
  rpc<{ rows: DeviationRow[] }>("deviations", { crop, from_date: fromDate, to_date: toDate });

export interface ForecastWeek {
  iso_year: number;
  iso_week: number;
  week_start: string;
  forecast: number;
  actual: number;
  committed: number;
  /** (actual - forecast) / forecast * 100; null when forecast is 0 or the week is still ahead. */
  error_pct: number | null;
}

export interface ForecastUnit {
  unit: string;
  /** Forecast for weeks up to and including the current one. */
  forecast: number;
  forecast_to_date: number;
  actual: number;
  /** Judged on forecast_to_date only. */
  error_pct: number | null;
}

export interface ForecastTotals {
  /** Every week in the range, future ones included. */
  forecast: number;
  forecast_to_date: number;
  actual: number;
  committed: number;
  error_pct: number | null;
}

export interface ForecastSummary {
  uom: string;
  weeks: ForecastWeek[];
  units: ForecastUnit[];
  totals: ForecastTotals;
  seasons: Array<{ year: number; actual: number }>;
  /** Colour thresholds (Settings > Bands): see lib/bands.ts. */
  bands: Bands;
  /** Per Field Crop and unit; empty for a section without field crops. */
  by_crop?: ForecastCrop[];
  /** The crop's blocks (leaf units, not retired) with their farm: the Farm and Block filter options. */
  blocks?: Array<{ unit: string; farm: string | null }>;
}

export interface ForecastCrop {
  field_crop: string | null;
  sub_crop?: string | null;
  uom: string | null;
  forecast: number;
  forecast_to_date: number;
  actual: number;
  committed: number;
  error_pct: number | null;
}

export const forecastSummary = (crop: string, fromDate: string, toDate: string, farm = "", block = "") =>
  rpc<ForecastSummary>("forecast_summary", { crop, from_date: fromDate, to_date: toDate, farm: farm || null, block: block || null });

// -- Records: each returns {rows} or {name} ----------------------------------

export type Rows<T = Row> = { rows: T[] };
export type Saved = { name: string };

export const listSamples = (crop: string, unit?: string | null) =>
  rpc<Rows>("list_samples", { crop, unit: unit ?? null });
export const saveSample = (data: Row) => rpc<Saved>("save_sample", { data });

export const saveHarvest = (data: Row) => rpc<Saved>("save_harvest", { data });
export const listHarvests = (crop: string, fromDate: string, toDate: string) =>
  rpc<Rows>("list_harvests", { crop, from_date: fromDate, to_date: toDate });

export const listCommitments = (crop: string) => rpc<Rows>("list_commitments", { crop });
export const saveCommitment = (data: Row) => rpc<Saved>("save_commitment", { data });

export const listOperations = (crop: string) => rpc<Rows>("list_operations", { crop });
export const saveOperation = (data: Row) => rpc<Saved>("save_operation", { data });

export const listProtocols = (crop: string) => rpc<Rows>("list_protocols", { crop });
