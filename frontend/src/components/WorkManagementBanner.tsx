import { useState } from "react";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/Toast";
import { isError } from "@/lib/frappe";
import { connectWorkManagement, type LabourModeStatus, type WmBridgeStatus, type WmGaps } from "@/lib/labourpay-api";
import { cn } from "@/lib/utils";

export const WM_POINTER = "Labour is recorded in Work Management (and its app).";
export const WM_ADVICE = "Work Management is installed — connect it so labour runs there.";

const BOX = "rounded-[var(--sd-radius-toast)] bg-[var(--sd-alert-info)] px-4 py-3 text-[13px] text-[var(--sd-ink)]";
const SHOWN = 6;

/** Names, the first few and a count of the rest. */
function names(list: string[]): string {
  const head = list.slice(0, SHOWN).join(", ");
  return list.length > SHOWN ? `${head} and ${list.length - SHOWN} more` : head;
}

/** True when the status carries the dry check (Work Management installed). */
export const hasGaps = (g: WmGaps | null | undefined): boolean =>
  !!g && (g.farms_unmapped !== undefined || g.units_without_warehouse !== undefined || g.operations_without_task !== undefined);

/**
 * What production cannot yet say for Work Management: farms with no WM project, units with no warehouse
 * (WM's block), operations with no WM activity. Compact: one line per kind, a few names each.
 */
export function WmGapsList({ gaps, className }: { gaps: WmGaps; className?: string }) {
  const farms = gaps.farms_unmapped ?? [];
  const units = gaps.units_without_warehouse ?? [];
  const ops = gaps.operations_without_task ?? [];
  if (!farms.length && !units.length && !ops.length) {
    return (
      <p data-testid="wm-gaps" className={cn("text-[12.5px] text-[var(--sd-muted)]", className)}>
        Setup check: every farm has a Work Management project, every unit a warehouse and every operation an activity.
      </p>
    );
  }
  const lines: [string, string, number][] = [
    ["Farms without a Work Management project", names(farms), farms.length],
    ["Units without a warehouse", names(units.map((u) => u.unit_name || u.unit)), units.length],
    ["Operations without a Work Management activity", names(ops.map((o) => (o.crop ? `${o.operation_name} (${o.crop})` : o.operation_name))), ops.length],
  ];
  return (
    <div data-testid="wm-gaps" className={cn("flex flex-col gap-1 text-[12.5px]", className)}>
      <span className="font-medium text-[var(--sd-ink)]">Setup gaps: tasks on these cannot reach Work Management yet</span>
      <ul className="flex flex-col gap-0.5">
        {lines
          .filter(([, , n]) => n > 0)
          .map(([label, list, n]) => (
            <li key={label} className="text-[var(--sd-muted)]">
              <span className="text-[var(--sd-ink)]">
                {label} ({n}):
              </span>{" "}
              {list}
            </li>
          ))}
      </ul>
    </div>
  );
}

/**
 * The labour connection on a labour page. Work Management not installed: nothing. Installed but not
 * connected: the advice, with Connect for a manager (then the setup gaps). Connected: the pointer to
 * Work Management.
 */
export function WorkManagementBanner({
  status,
  onChange,
  showGaps = true,
  className,
}: {
  status: LabourModeStatus | null;
  /** Called with the new state after connecting. */
  onChange?: (next: WmBridgeStatus) => void;
  /** Show the setup gaps returned by Connect (Settings shows its own list). */
  showGaps?: boolean;
  className?: string;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [gaps, setGaps] = useState<WmBridgeStatus | null>(null);

  // without a parent to tell, the banner keeps the state Connect answered with
  const s = !onChange && gaps ? gaps : status;
  if (!s || !s.wm_installed) return null;

  async function connect() {
    setBusy(true);
    const r = await connectWorkManagement();
    setBusy(false);
    if (isError(r)) return void toast(r.error, "error");
    setGaps(r);
    toast("Connected to Work Management. Labour is now recorded there.");
    onChange?.(r);
  }

  if (s.connected) {
    return (
      <div role="note" data-testid="wm-banner" className={cn(BOX, "flex flex-col gap-2", className)}>
        <span className="font-medium">{s.message || WM_POINTER}</span>
        {showGaps && gaps && hasGaps(gaps) && <WmGapsList gaps={gaps} />}
      </div>
    );
  }
  if (!s.advice) return null;
  return (
    <div role="note" data-testid="wm-banner" className={cn(BOX, "flex flex-wrap items-center gap-3", className)}>
      <span className="min-w-0 flex-1 font-medium">{s.advice_message || WM_ADVICE}</span>
      {s.can_manage && s.can_connect && (
        <Button type="button" size="sm" disabled={busy} onClick={() => void connect()}>
          {busy ? "Connecting…" : "Connect"}
        </Button>
      )}
    </div>
  );
}
