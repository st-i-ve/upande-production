/**
 * Casual labour roster and KPIs (`upande_production.api.labourers`).
 *
 * Work only: a daily target is a yardstick. Production keeps no pay (Work Management does).
 */
import { call, type Envelope } from "@/lib/frappe";
import type { UomQty } from "@/lib/format";

const PREFIX = "upande_production.api.labourers.";
const rpc = <T>(name: string, args: Record<string, unknown> = {}): Promise<Envelope<T>> => call<T>(PREFIX + name, args);

export interface RosterRow {
  name: string;
  employee: string;
  employee_name: string;
  department: string | null;
  designation: string | null;
  image: string | null;
  active: 0 | 1;
  /** Employee id of the supervisor. */
  supervisor: string | null;
  supervisor_name: string | null;
  /** The person's production teams joined by ", " (null when in none). */
  crew: string | null;
  teams?: string[];
  /** Number of per-person target overrides. */
  overrides: number;
  days_worked: number;
  qty_by_uom: UomQty[];
  entries: number;
  target_days: number;
  met_days: number;
  /** % of target-bearing days that met the daily target; null when no day had a target. */
  hit_rate: number | null;
}

export interface RosterTotals {
  labourers: number;
  active: number;
  working: number;
  days_worked: number;
  qty_by_uom: UomQty[];
  hit_rate: number | null;
  target_days: number;
}

export interface RosterDay {
  key: string;
  labourers: number;
  hit_rate: number | null;
}

export interface RosterFilters {
  search?: string;
  department?: string;
  designation?: string;
  /** "1" active, "0" inactive, "" all */
  active?: string;
}

export const listLabourers = (crop: string, fromDate: string, toDate: string, f: RosterFilters = {}) =>
  rpc<{ rows: RosterRow[]; days: RosterDay[]; totals: RosterTotals }>("list_labourers", {
    crop,
    from_date: fromDate,
    to_date: toDate,
    search: f.search ?? "",
    department: f.department ?? "",
    designation: f.designation ?? "",
    active: f.active ?? "",
  });

export interface OperationKpi {
  operation: string;
  operation_name: string;
  uom: string | null;
  qty: number;
  days: number;
  avg_per_day: number | null;
  target: number | null;
  target_uom: string | null;
  override: boolean;
  target_days: number;
  met_days: number;
  hit_rate: number | null;
  /** Average per day as a % of the daily target. */
  avg_vs_target: number | null;
  entries: number;
}

export interface DailyPoint {
  date: string;
  operation: string;
  operation_name: string;
  uom: string | null;
  qty: number;
  target: number | null;
  met: boolean | null;
}

export interface RecentWork {
  name: string;
  work_date: string;
  unit: string;
  operation: string;
  operation_name: string;
  qty: number;
  uom: string | null;
  target: number | null;
  target_uom: string | null;
  day_qty: number;
  target_met: boolean | null;
}

export interface TargetOverride {
  operation: string;
  operation_name: string;
  target: number;
  uom: string | null;
}

export interface LabourerDetail {
  employee: string;
  employee_name: string;
  department: string | null;
  designation: string | null;
  image: string | null;
  on_roster: boolean;
  active: boolean | null;
  supervisor: string | null;
  supervisor_name: string | null;
  /** The person's production teams joined by ", " (null when in none). */
  crew: string | null;
  teams?: string[];
  kpis: {
    days_worked: number;
    entries: number;
    qty_by_uom: UomQty[];
    target_days: number;
    met_days: number;
    hit_rate: number | null;
    avg_vs_target: number | null;
  };
  by_operation: OperationKpi[];
  daily: DailyPoint[];
  recent: RecentWork[];
  pending_entries: number;
  targets: TargetOverride[];
}

export const getLabourerDetail = (crop: string, employee: string, fromDate: string, toDate: string) =>
  rpc<LabourerDetail>("labourer_detail", { crop, employee, from_date: fromDate, to_date: toDate });

export interface Candidate {
  name: string;
  employee_name: string;
  department: string | null;
  designation: string | null;
  image: string | null;
}

export const candidateEmployees = (f: { search?: string; department?: string; designation?: string } = {}) =>
  rpc<{ people: Candidate[]; departments: string[]; designations: string[] }>("candidate_employees", {
    search: f.search ?? "",
    department: f.department ?? "",
    designation: f.designation ?? "",
    limit: 300,
  });

/** `team`: an existing production team the added people join (sent as `crew`). */
export const addLabourers = (employees: string[], supervisor?: string | null, team?: string | null) =>
  rpc<{ added: string[]; skipped: string[] }>("add_labourers", { employees, supervisor: supervisor || null, crew: team || null });

export interface LabourerPatch {
  active?: boolean;
  supervisor?: string | null;
  /** The person's production teams, exactly (replaces their memberships). */
  teams?: string[];
  targets?: { operation: string; daily_target: number; uom?: string | null }[];
}

export const saveLabourer = (employee: string, patch: LabourerPatch) =>
  rpc<{ name: string }>("save_labourer", {
    employee,
    ...(patch.active !== undefined ? { active: patch.active ? 1 : 0 } : {}),
    ...(patch.supervisor !== undefined ? { supervisor: patch.supervisor ?? "" } : {}),
    ...(patch.teams !== undefined ? { teams: patch.teams } : {}),
    ...(patch.targets !== undefined ? { targets: patch.targets } : {}),
  });

export const removeLabourer = (employee: string) =>
  rpc<{ removed: boolean; deactivated: boolean }>("remove_labourer", { employee });

/** Active supervisors for the default-supervisor pickers; `current` keeps an old supervisor visible. */
export const getSupervisorOptions = (crop?: string | null, current?: string | null) =>
  rpc<Array<{ name: string; employee_name: string; user: string | null }>>("get_supervisor_options", { crop: crop || null, current: current || null });

// -- production teams ----------------------------------------------------------

export interface TeamMember {
  employee: string;
  employee_name: string;
  image: string | null;
  /** An active Employee. */
  active: boolean;
}

/** A named group of workers picked together onto a task. Blank farm / crop = serves every one. */
export interface ProductionTeam {
  name: string;
  team_name: string;
  enabled: boolean;
  farm: string | null;
  crop: string | null;
  team_leader: string | null;
  team_leader_name: string | null;
  member_count: number;
  members: TeamMember[];
}

export const listTeams = (f: { crop?: string | null; farm?: string | null; includeDisabled?: boolean; search?: string } = {}) =>
  rpc<{ teams: ProductionTeam[]; can_edit: boolean }>("list_teams", {
    crop: f.crop || null,
    farm: f.farm || null,
    include_disabled: f.includeDisabled ? 1 : 0,
    search: f.search ?? "",
  });

export interface TeamInput {
  /** The team's current name when editing; absent to create. */
  name?: string | null;
  team_name: string;
  enabled: boolean;
  farm?: string | null;
  crop?: string | null;
  team_leader?: string | null;
  /** Employee ids; replaces the member list. */
  members?: string[];
}

export const saveTeam = (t: TeamInput) =>
  rpc<{ name: string }>("save_team", {
    name: t.name || null,
    team_name: t.team_name,
    enabled: t.enabled ? 1 : 0,
    farm: t.farm || null,
    crop: t.crop || null,
    team_leader: t.team_leader || null,
    ...(t.members !== undefined ? { members: t.members } : {}),
  });

export const deleteTeam = (name: string) => rpc<{ deleted: string }>("delete_team", { name });
