import { useEffect, useMemo, useState } from "react";
import { useDraftFields } from "@/hooks/useDialogDraft";
import { DraftBar } from "@/components/DraftBar";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { DatePicker } from "@/components/DatePicker";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SearchPicker } from "@/components/ui/search-picker";
import { BlockNotice, OverrideReasonDialog } from "@/components/rules/RuleParts";
import { ruleFailure, type RuleFailure } from "@/lib/rules";
import { getSupervisorOptions, savePlanTasks, type UnitRow } from "@/lib/api";
import { isError } from "@/lib/frappe";
import { addDays } from "@/components/plan/fmt";
import { num, ymd } from "@/lib/utils";

export interface OperationOption {
  name: string;
  operation_name: string;
  work_uom: string | null;
  /** The crops it is kept for; empty or absent: every crop in the group. */
  field_crops?: string[];
}

/** The operations that fit a unit growing `crops` (none known: every operation). */
export function operationsFor<T extends OperationOption>(operations: T[], crops: string[]): T[] {
  if (!crops.length) return operations;
  return operations.filter((o) => !o.field_crops?.length || o.field_crops.some((c) => crops.includes(c)));
}

/** Plan one more task in the chosen week. */
export function AddTaskDialog({
  crop,
  usesCycles = true,
  farm,
  year,
  week,
  weekStart,
  unitLabel,
  units,
  operations,
  onClose,
  onAdded,
}: {
  crop: string;
  usesCycles?: boolean;
  farm: string;
  year: number;
  week: number;
  weekStart: Date;
  unitLabel: string;
  units: UnitRow[];
  operations: OperationOption[];
  onClose: () => void;
  onAdded: () => void;
}) {
  const min = ymd(weekStart);
  const max = ymd(addDays(weekStart, 6));
  const [unit, setUnit] = useState("");
  const [operation, setOperation] = useState("");
  const [planned, setPlanned] = useState("");
  const [due, setDue] = useState(min);
  const [supervisor, setSupervisor] = useState("");
  const [supervisors, setSupervisors] = useState<{ value: string; label: string }[]>([]);

  useEffect(() => {
    let live = true;
    void getSupervisorOptions(crop).then((r) => {
      if (!live || !Array.isArray(r)) return;
      setSupervisors(r.map((s) => ({ value: s.name, label: s.employee_name || s.name })));
    });
    return () => {
      live = false;
    };
  }, [crop]);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [rule, setRule] = useState<RuleFailure | null>(null);
  const draft = useDraftFields({
    key: `add-task:${crop}:${farm}:${year}:${week}`,
    open: true,
    fields: { unit: [unit, setUnit], operation: [operation, setOperation], planned: [planned, setPlanned], due: [due, setDue], supervisor: [supervisor, setSupervisor] },
  });

  // One choice per running cycle: a block can run several at once (Hass and Fuerte), and the task must land on
  // the one picked. A block with no running cycle (or a crop without cycles) is one choice on its own.
  const unitOptions = useMemo(
    () =>
      units
        .filter((u) => !u.is_group)
        .flatMap((u) => {
          const running = usesCycles ? (u.cycles ?? []) : [];
          const crops = [...new Set([u.field_crop, ...(u.cycles ?? []).map((c) => c.field_crop)].filter((c): c is string => !!c))];
          if (!running.length) return [{ value: u.name, label: u.item ? `${u.name} · ${u.item}` : u.name, short: u.name, unit: u.name, cycle: usesCycles ? (u.current_cycle ?? null) : null, crops }];
          return running.map((c) => {
            const what = c.variety || c.item || c.name;
            return { value: c.name, label: `${u.name} · ${what}${running.length > 1 ? ` (${c.name})` : ""}`, short: `${u.name} · ${what}`, unit: u.name, cycle: c.name, crops: c.field_crop ? [c.field_crop] : crops };
          });
        }),
    [units, usesCycles],
  );
  // Only the operations kept for the picked unit's crop ("Napier trimming" is not offered on an avocado block).
  const unitCrops = useMemo(() => unitOptions.find((o) => o.value === unit)?.crops ?? [], [unitOptions, unit]);
  const fitting = useMemo(() => operationsFor(operations, unitCrops), [operations, unitCrops]);
  const opOptions = useMemo(
    () => fitting.map((o) => ({ value: o.name, label: o.operation_name || o.name, short: o.operation_name || o.name })),
    [fitting],
  );
  // a unit change that rules the chosen operation out clears it
  useEffect(() => {
    if (operation && operations.length && !fitting.some((o) => o.name === operation)) setOperation("");
  }, [fitting, operation, operations.length]);
  const op = operations.find((o) => o.name === operation);
  const ready = !!unit && !!operation && !!due;

  async function save(overrideReason?: string) {
    setBusy(true);
    setFailure(null);
    setRule(null);
    const picked = unitOptions.find((o) => o.value === unit);
    const r = await savePlanTasks(crop, farm, year, week, [
      {
        unit: picked?.unit ?? unit,
        cycle: picked?.cycle ?? null,
        operation,
        planned_qty: num(planned),
        uom: op?.work_uom ?? null,
        due_date: due,
        supervisor: supervisor || null,
      },
    ], overrideReason ?? null);
    setBusy(false);
    if (isError(r)) {
      const rf = ruleFailure(r);
      if (rf) setRule(rf);
      else setFailure(r.error);
      return;
    }
    draft.clear();
    onAdded();
  }

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-md" aria-describedby="add-desc">
        <DialogHeader>
          <DialogTitle>Add task</DialogTitle>
          <DialogDescription id="add-desc">
            Planned for week {week}, {year} · {farm}
          </DialogDescription>
        </DialogHeader>
        <DraftBar restored={draft.restored} onDiscard={draft.discard} />
        <div className="flex flex-col gap-1.5">
          <Label>{unitLabel}</Label>
          <SearchPicker value={unit} onChange={setUnit} options={unitOptions} placeholder={`Choose a ${unitLabel.toLowerCase()}`} label={unitLabel} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label>Operation</Label>
          <SearchPicker value={operation} onChange={setOperation} options={opOptions} placeholder="Choose an operation" label="Operation" />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="add-qty">Planned quantity{op?.work_uom ? ` (${op.work_uom})` : ""}</Label>
            <Input id="add-qty" inputMode="decimal" className="tabular-nums" value={planned} onChange={(e) => setPlanned(e.target.value)} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label>Due date</Label>
            <DatePicker variant="field" value={due} onChange={setDue} min={min} max={max} aria-label="Due date" />
          </div>
        </div>
        {supervisors.length > 0 && (
          <div className="flex flex-col gap-1.5">
            <Label>Supervisor (optional)</Label>
            <SearchPicker value={supervisor} onChange={setSupervisor} options={supervisors} placeholder="None" label="Supervisor" />
          </div>
        )}
        {rule?.status === "Block" && <BlockNotice breaches={rule.breaches} />}
        {failure && (
          <p role="alert" className="rounded-[var(--sd-radius)] bg-[var(--sd-alert-error)] px-3 py-2 text-[13px] text-[var(--sd-ink)]">
            {failure}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button onClick={() => void save()} disabled={busy || !ready || rule?.status === "Block"}>
            {busy ? "Adding…" : "Add task"}
          </Button>
        </div>
      </DialogContent>
      {rule?.status === "Warn" && (
        <OverrideReasonDialog breaches={rule.breaches} busy={busy} onCancel={() => setRule(null)} onConfirm={(reason) => void save(reason)} />
      )}
    </Dialog>
  );
}
