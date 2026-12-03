import type { PlanTask } from "@/lib/api";
import type { WmTaskStatus } from "@/lib/labourpay-api";
import { money, q } from "@/components/plan/fmt";

/** The task's last send to Work Management failed (refused or an error): a manager can send it again. */
export const wmFailed = (t: Pick<PlanTask, "wm_delivery_status">): boolean =>
  t.wm_delivery_status === "refused" || t.wm_delivery_status === "error";

/**
 * One plan task as Work Management sees it (read only): its state, quantity fulfilled, confirmed
 * (quantity, person-days, amount) and paid. Read back on page load; falls back to the figures last kept on
 * the row. A failed send shows WM's message instead.
 */
export function WmTaskLine({ task, status }: { task: PlanTask; status?: WmTaskStatus | null }) {
  const uom = task.uom ? ` ${task.uom}` : "";
  if (wmFailed(task)) {
    return (
      <span data-testid="wm-task-failed" className="basis-full text-[12px] text-[var(--sd-data-red)]">
        Not in Work Management ({task.wm_delivery_status}){task.wm_delivery_message ? `: ${task.wm_delivery_message}` : ""}
      </span>
    );
  }
  const state = status?.state ?? task.wm_state;
  if (!status && !state && !task.wm_delivery_status) return null;
  const fulfilled = status ? status.fulfilled_qty : task.wm_fulfilled_qty;
  const confirmedQty = status ? status.confirmed?.quantity : task.wm_confirmed_qty;
  const personDays = status ? status.confirmed?.person_days : task.wm_person_days;
  const confirmedAmount = status?.confirmed?.amount;
  const paidDays = status?.paid?.person_days;
  const paidAmount = status?.paid?.amount;
  const parts: string[] = [];
  if (fulfilled) parts.push(`fulfilled ${q(fulfilled)}${uom}`);
  if (confirmedQty || personDays) {
    const bits = [confirmedQty ? `${q(confirmedQty)}${uom}` : null, personDays ? `${q(personDays)} person-days` : null, confirmedAmount != null ? money(confirmedAmount) : null];
    parts.push(`confirmed ${bits.filter(Boolean).join(", ")}`);
  }
  if (paidDays || paidAmount != null) {
    const bits = [paidDays ? `${q(paidDays)} person-days` : null, paidAmount != null ? money(paidAmount) : null];
    parts.push(`paid ${bits.filter(Boolean).join(", ")}`);
  }
  return (
    <span data-testid="wm-task-line" className="basis-full text-[12px] text-[var(--sd-muted)]">
      <span className="font-medium text-[var(--sd-ink)]">Work Management:</span> {state || "sent"}
      {parts.length > 0 && ` · ${parts.join(" · ")}`}
    </span>
  );
}
