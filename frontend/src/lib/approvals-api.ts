/**
 * Typed wrappers for `upande_production.api.approvals`.
 *
 * Supervisors key work in as drafts (`Pending`). A manager approves it (it then counts toward done qty)
 * or sends it back with a note (`Sent Back`); the supervisor fixes it and resubmits. No pay fields:
 * Work Management prices and pays the work. Every function resolves to an `Envelope<T>`; check `isError(r)` first.
 */

import { call, type Envelope } from "@/lib/frappe";

const PREFIX = "upande_production.api.approvals.";
const rpc = <T>(name: string, args: Record<string, unknown> = {}): Promise<Envelope<T>> =>
  call<T>(PREFIX + name, args);

export type ApprovalStatus = "Pending" | "Approved" | "Sent Back";

/** One keyed row (a Casual Labour Work draft or approved entry). */
export interface ApprovalEntry {
  name: string;
  employee: string;
  employee_name: string | null;
  qty: number;
  uom: string | null;
  target?: number | null;
  target_uom?: string | null;
  day_qty?: number;
  target_met?: boolean | null;
  work_date: string;
  approval_status: ApprovalStatus;
  review_note: string | null;
  rule_status?: "OK" | "Warn" | "Block";
  rule_notes?: string | null;
  override_reason?: string | null;
}

/** One card: a supervisor's submission for a plan task (or an unplanned unit + operation + date). */
export interface ApprovalGroup {
  /** Stable id for the card. */
  key: string;
  /** `Checked` only in the manager's approve queue (the assistant has checked it). */
  status: ApprovalStatus | "Checked";
  crop: string;
  unit: string;
  unit_name: string;
  /** The block's farm. */
  farm?: string | null;
  operation: string;
  operation_name: string;
  /** The operation's colour, for the activity dot. */
  color?: string | null;
  plan: string | null;
  plan_year: number | null;
  plan_week: number | null;
  plan_task: string | null;
  /** Null for unplanned work. */
  task_planned_qty: number | null;
  /** Approved qty only. */
  task_done_qty: number | null;
  task_pending_qty: number | null;
  task_status: string | null;
  /** The plan task's note. */
  note: string | null;
  unplanned: 0 | 1;
  uom: string | null;
  work_date: string;
  /** User id (email) of the keying supervisor. */
  submitted_by: string;
  submitted_by_name: string;
  /** Earliest creation time of the rows. */
  created: string;
  age_days: number;
  /** Pending for at least `stale_days`. */
  stale: boolean;
  total_qty: number;
  /** Worst activity-rule flag over the rows, the rules' messages and the reason the supervisor gave. */
  rule_status?: "OK" | "Warn" | "Block";
  rule_notes?: string | null;
  override_reason?: string | null;
  review_note: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  /** Pending work whose task an assistant manager assigned: it wants a check before approval. */
  needs_check?: boolean;
  checked_by?: string | null;
  checked_by_name?: string | null;
  checked_at?: string | null;
  /** User of the manager whose team assigned the task; null when it has no team. */
  team_manager?: string | null;
  /** The task belongs to another manager's team: acting on it needs a confirm. */
  other_team?: boolean;
  /** Casual Labour Work names in this card: pass these to approve / sendBack / resubmit. */
  names: string[];
  entries: ApprovalEntry[];
}

export interface ApprovalList {
  groups: ApprovalGroup[];
  /** Cards per status (ignoring the status filter) plus how many Pending cards are stale. */
  counts: Record<ApprovalStatus, number> & { Checked?: number; stale: number; /** Cards in the requested queue (Checked included for approve). */ queue?: number };
  stale_days: number;
  /** Labour runs in Work Management: what is listed is read-only here (approve, check, send back step aside). */
  labour_in_work_management?: boolean;
}

export interface ApprovalFilters {
  status?: ApprovalStatus;
  fromDate?: string | null;
  toDate?: string | null;
  /** Work on this farm's blocks. */
  farm?: string | null;
  unit?: string | null;
  operation?: string | null;
  /** User id of the keying supervisor. */
  supervisor?: string | null;
  /** `check`: an assistant's queue. `approve`: a manager's (Pending and Checked). */
  queue?: "check" | "approve" | null;
  /** A manager sees every team's work, not just their own (default: their team's and work with no team). */
  allTeams?: boolean;
}

/** Pending is unbounded; with no `fromDate`, Approved history is limited to the last 60 days. */
export const listApprovals = (crop: string | null, f: ApprovalFilters = {}) =>
  rpc<ApprovalList>("list_approvals", {
    crop,
    status: f.status ?? "Pending",
    from_date: f.fromDate ?? null,
    to_date: f.toDate ?? null,
    farm: f.farm ?? null,
    unit: f.unit ?? null,
    operation: f.operation ?? null,
    supervisor: f.supervisor ?? null,
    queue: f.queue ?? null,
    all_teams: f.allTeams ? 1 : 0,
  });

/** Managers only. Submits the drafts, so they count. All-or-nothing. */
export const approve = (names: string[], uncheckedOk: 0 | 1 = 0, confirmOtherTeam: 0 | 1 = 0) =>
  rpc<{ approved: string[] }>("approve", { names, unchecked_ok: uncheckedOk, ...(confirmOtherTeam ? { confirm_other_team: 1 } : {}) });


/** Assistant managers. Marks Pending work Checked so a manager can approve it. */
export const checkWork = (names: string[]) => rpc<{ checked: string[] }>("check", { names });

/** Managers only. `note` is required. */
export const sendBack = (names: string[], note: string, confirmOtherTeam: 0 | 1 = 0) =>
  rpc<{ sent_back: string[] }>("send_back", { names, note, ...(confirmOtherTeam ? { confirm_other_team: 1 } : {}) });

export interface ResubmitEdit {
  name: string;
  qty?: number;
  employee?: string;
}

/** Supervisors and managers. Only Sent Back entries; optional edits are applied, then back to Pending. */
export const resubmit = (names: string[], entries?: ResubmitEdit[]) =>
  rpc<{ resubmitted: string[] }>("resubmit", { names, entries: entries ?? null });

export interface ApprovalCropCount {
  crop: string;
  crop_key: string | null;
  /** Pending cards. */
  pending: number;
  stale: number;
  team_pending?: number;
  /** Protocol versions awaiting approval for this crop. */
  protocols_pending?: number;
}

export interface ApprovalCounts {
  crops: ApprovalCropCount[];
  /** Pending cards the badge shows: a manager's own team (and unowned work) unless `all_teams`. */
  total: number;
  /** Pending cards of every team. */
  all_total?: number;
  /** Pending cards in this manager's team (and unowned work). */
  team_total?: number;
  /** Work waiting for this assistant manager's check. */
  to_check?: number;
  /** All crops. */
  protocols_pending?: number;
  /** Cycle change requests waiting for a manager (managers only). */
  cycle_changes?: number;
  stale: number;
  stale_days: number;
}

export const approvalCounts = (allTeams = false) => rpc<ApprovalCounts>("approval_counts", allTeams ? { all_teams: 1 } : {});
