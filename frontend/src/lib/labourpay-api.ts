/**
 * Labour (`upande_production.api.labourpay`): the Labour settings, the Work Management link and attendance.
 * Production keeps no pay or rates: Work Management holds them. Writes need a manager.
 */
import { call, type Envelope } from "@/lib/frappe";
import type { LabourTerm } from "@/lib/labour-term";

const PREFIX = "upande_production.api.labourpay.";
const rpc = <T>(name: string, args: Record<string, unknown> = {}): Promise<Envelope<T>> => call<T>(PREFIX + name, args);

/**
 * The labour connection. Built-in (the default, and always when Work Management is not installed): production
 * records labour itself. Work Management (a manager connected it): production sends plan tasks to WM and reads
 * back what WM did; crews, work entry, attendance and labour approvals are recorded in WM (and its app).
 */
export interface LabourModeStatus {
  mode: "Built-in" | "Work Management";
  wm_installed: boolean;
  /** WM is installed and can receive production's tasks (has its inbound module). */
  wm_inbound: boolean;
  /** A manager may connect now: installed, can receive, not yet connected. */
  can_connect: boolean;
  connected: boolean;
  /** Installed but not connected: the labour pages advise connecting. */
  advice: boolean;
  /** Production's own labour entry steps aside (same as connected). */
  labour_in_work_management: boolean;
  /** The pointer when connected ("Labour is recorded in Work Management (and its app)."). */
  message: string | null;
  /** The advice when installed but not connected (or an "update Work Management" variant). */
  advice_message: string | null;
  connected_on?: string | null;
  connected_by?: string | null;
  /** The viewer is a production manager (may connect / disconnect). */
  can_manage?: boolean;
}

/** What a failed read means: built-in labour, Work Management not installed. */
export const BUILTIN_MODE: LabourModeStatus = {
  mode: "Built-in",
  wm_installed: false,
  wm_inbound: false,
  can_connect: false,
  connected: false,
  advice: false,
  labour_in_work_management: false,
  message: null,
  advice_message: null,
  can_manage: false,
};

export const labourModeStatus = () => rpc<LabourModeStatus>("labour_mode_status");

/** The dry check of what production cannot yet say for Work Management. Present only when WM is installed. */
export interface WmGaps {
  farms_mapped?: { farm: string; project: string }[];
  farms_unmapped?: string[];
  units_without_warehouse?: { unit: string; unit_name: string | null; farm: string | null }[];
  operations_without_task?: { name: string; operation_name: string; crop: string | null }[];
}

export type WmBridgeStatus = LabourModeStatus & WmGaps;

export const wmBridgeStatus = () => rpc<WmBridgeStatus>("wm_bridge_status");
/** Manager only. Answers with the connection and the setup gaps. */
export const connectWorkManagement = () => rpc<WmBridgeStatus>("connect_work_management");
/** Manager only. Back to built-in labour; what was sent stays in Work Management. */
export const disconnectWorkManagement = () => rpc<LabourModeStatus>("disconnect_work_management");

/** Manager only. Re-sends a plan's tasks that never reached Work Management or failed. */
export const wmSendPlan = (plan: string) =>
  rpc<{ sent: number; results: Record<string, unknown>[] }>("wm_send_plan", { plan });

/** What Work Management did with one plan task (read only). `amount` only for viewers who may see pay. */
export interface WmTaskStatus {
  planner: string | null;
  state: string | null;
  quantity: number;
  fulfilled_qty: number;
  confirmed: { quantity?: number; person_days?: number; amount?: number };
  paid: { person_days?: number; amount?: number };
  team_leader?: string | null;
}

export const wmPlanStatus = (plans: string | string[]) =>
  rpc<{ connected: boolean; tasks: Record<string, WmTaskStatus> }>("wm_plan_status", { plans });

/** The Labour settings; the server sends the connection's fields alongside. */
export interface LabourSettings extends Partial<LabourModeStatus> {
  labour_mode: string;
  duplicate_rule: string;
  multiple_jobs_per_day: string;
  attendance_required: number;
  attendance_source: string;
  max_backdate_days: number;
  /** The farm's word for its casual workers, as stored (free text) and its singular (blank: worked out). */
  labour_term?: string;
  labour_term_singular?: string;
  /** The word in force: {plural, singular}. */
  term?: LabourTerm;
  /** Allowed values for each Select field (labour_mode is not one: it changes by connect / disconnect). */
  options: Record<string, string[]>;
}

export const getLabourSettings = () => rpc<LabourSettings>("get_labour_settings");
export const saveLabourSettings = (values: Record<string, unknown>) => rpc<LabourSettings>("save_labour_settings", { values });

export const ATTENDANCE_STATUSES = ["Present", "Half Day", "Absent", "On Leave", "Off"] as const;
export type AttendanceStatus = (typeof ATTENDANCE_STATUSES)[number];

export interface AttendanceRow {
  name: string;
  employee: string;
  employee_name: string;
  status: AttendanceStatus;
  farm: string | null;
  note: string | null;
}

export const attendanceDay = (date: string, farm?: string) =>
  rpc<{ date: string; rows: AttendanceRow[] }>("attendance_day", farm ? { date, farm } : { date });
export const markAttendance = (employees: string[], date: string, status: AttendanceStatus, farm?: string, note?: string) =>
  rpc<{ marked: number; names: string[] }>("mark_attendance", { employees, date, status, ...(farm ? { farm } : {}), ...(note ? { note } : {}) });
