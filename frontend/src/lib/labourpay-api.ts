/**
 * Labour (`upande_production.api.labourpay`): the Labour settings, the Work Management link and attendance.
 * Production keeps no pay or rates: Work Management holds them. Writes need a manager.
 */
import { call, type Envelope } from "@/lib/frappe";

const PREFIX = "upande_production.api.labourpay.";
const rpc = <T>(name: string, args: Record<string, unknown> = {}): Promise<Envelope<T>> => call<T>(PREFIX + name, args);

export interface LabourModeStatus {
  mode: "Automatic" | "Built-in only";
  wm_installed: boolean;
  wm_active: boolean;
}

export const labourModeStatus = () => rpc<LabourModeStatus>("labour_mode_status");

export interface LabourSettings {
  labour_mode: string;
  duplicate_rule: string;
  multiple_jobs_per_day: string;
  attendance_required: number;
  attendance_source: string;
  max_backdate_days: number;
  /** Allowed values for each Select field. */
  options: Record<string, string[]>;
  wm_installed?: boolean;
  wm_active?: boolean;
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
