import { useCallback, useEffect, useState } from "react";
import { DatePicker } from "@/components/DatePicker";
import { useToast } from "@/components/Toast";
import { StageChip } from "@/components/varieties/StageChip";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Picker } from "@/components/ui/picker";
import { cycleOutlook, type Cycle, type CycleOutlook, type KeyEvent } from "@/lib/api";
import { cutBack } from "@/lib/cycle-setup-api";
import { isError } from "@/lib/frappe";
import { shortDate } from "@/lib/format";
import { getCycleStages, setStageActual, type CycleStage } from "@/lib/varieties-api";
import { cn, todayISO } from "@/lib/utils";

/** What the next cycle's date rests on, in words. */
function nextCycleText(o: CycleOutlook | null, cycle: Cycle): string {
  const n = o?.next_cycle;
  if (n?.source === "started") return `${n.name} started ${shortDate(n.date)}`;
  if (n?.source === "cutback") return `${shortDate(n.date)}, at the cutback (week ${o?.cutback?.week})`;
  if (n?.source === "proposed") return `${shortDate(n.date)}, proposed (${n.name})`;
  if (n?.source === "harvest end") return `about ${shortDate(n.date)}, when harvest ends`;
  if (Number(cycle.due_for_uprooting)) return "None: due for uprooting";
  if (o?.pattern === "Continuous") return "None: harvested continuously until removal";
  if (o?.pattern === "Once") return "None: harvested once";
  return "—";
}

function Tile({ label, children, testId }: { label: string; children: React.ReactNode; testId: string }) {
  return (
    <div data-testid={testId} className="min-w-0 rounded-[var(--sd-radius)] bg-[var(--sd-bg-soft)] px-3 py-2.5">
      <div className="text-[11px] uppercase tracking-[0.08em] text-[var(--sd-quiet)]">{label}</div>
      <div className="mt-0.5 break-words text-[13px] text-[var(--sd-ink)]">{children}</div>
    </div>
  );
}

function EventRow({ e, today }: { e: KeyEvent; today: string }) {
  const done = e.task_status === "Done" || e.task_status === "Skipped";
  const past = e.date < today;
  return (
    <li data-testid={`key-event-${e.cycle_no}-${e.row}`} className={cn("flex flex-wrap items-center gap-x-3 gap-y-0.5 py-2 text-[13px] tabular-nums", (done || past) && !e.projected && "text-[var(--sd-muted)]")}>
      <span className="w-14 shrink-0 text-[var(--sd-quiet)]">Wk {e.week}</span>
      <span className="min-w-0 flex-1 break-words text-[var(--sd-ink)]">
        {e.operation_name}
        {e.kind === "cutback" && (
          <span className="ml-2 rounded-full bg-[var(--sd-alert-warn)] px-2 py-0.5 text-[11px] font-medium text-[var(--sd-sev-high)]">Cutback</span>
        )}
      </span>
      <span className="text-[var(--sd-muted)]">{shortDate(e.date)}</span>
      {e.task_status ? (
        <span className="rounded-full bg-[var(--sd-bg-soft)] px-2 py-0.5 text-[11px] text-[var(--sd-muted)]">{e.task_status}</span>
      ) : e.status === "assumed" ? (
        <span className="rounded-full bg-[var(--sd-bg-soft)] px-2 py-0.5 text-[11px] text-[var(--sd-muted)]" title="Before this cycle's records start: not tracked">
          Assumed
        </span>
      ) : null}
    </li>
  );
}

/**
 * A cycle at a glance: where it is now, what is next, when the next cycle starts; its protocol key activities by
 * week, its growth stages (for supervisors, the date a stage really began), and for managers Cut back now.
 */
export function CycleStageDialog({
  cycle,
  accent,
  canRecord,
  canCutBack = false,
  onClose,
  onChanged,
  onRecordDates,
  onEdit,
  onDelete,
  onClear,
}: {
  cycle: Cycle;
  accent: string;
  canRecord: boolean;
  /** Managers may cut a running repeat-harvest cycle back by hand. */
  canCutBack?: boolean;
  onClose: () => void;
  onChanged: () => void;
  /** Opens the actual flowering / harvest dates dialog. */
  onRecordDates?: () => void;
  /** Opens the Edit cycle form (managers). */
  onEdit?: () => void;
  /** Opens the delete dialog (a manager deletes, anyone else sends a request). */
  onDelete?: () => void;
  /** Opens the Clear block dialog for the cycle's block. */
  onClear?: () => void;
}) {
  const toast = useToast();
  const today = todayISO();
  const [stages, setStages] = useState<CycleStage[] | null>(null);
  const [outlook, setOutlook] = useState<CycleOutlook | null>(null);
  const [current, setCurrent] = useState<string | null>(cycle.current_stage ?? null);
  const [stage, setStage] = useState("");
  const [date, setDate] = useState(today);
  const [cutting, setCutting] = useState(false);
  const [cutDate, setCutDate] = useState(today);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const [r, o] = await Promise.all([getCycleStages(cycle.name), cycleOutlook(cycle.name)]);
    if (isError(r)) {
      toast(r.error, "error");
      setStages([]);
    } else {
      setStages(r.stages);
      setCurrent(r.current_stage);
    }
    setOutlook(isError(o) ? null : o);
  }, [cycle.name, toast]);

  useEffect(() => {
    void load();
  }, [load]);

  async function record(clear = false) {
    setBusy(true);
    const r = await setStageActual(cycle.name, stage, clear ? null : date);
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    toast(clear ? `${stage} date cleared.` : `${stage} recorded as started ${shortDate(date)}.`);
    onChanged();
    await load();
  }

  async function cut() {
    setBusy(true);
    const r = await cutBack(cycle.name, cutDate);
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    toast(r.next ? `Cut back ${shortDate(cutDate)}: ${r.next} started.` : `Cut back ${shortDate(cutDate)}: the block is due for uprooting.`);
    onChanged();
    onClose();
  }

  const chosen = stages?.find((s) => s.stage === stage);
  const events = outlook?.events ?? [];
  const ahead = outlook?.next_events ?? [];
  const next = outlook?.next_event;
  const showCut = canCutBack && !!outlook?.can_cut_back;

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-2xl" aria-describedby="stage-desc">
        <DialogHeader>
          <DialogTitle className="break-words">{cycle.unit} · {cycle.variety || cycle.item || cycle.name}</DialogTitle>
          <DialogDescription id="stage-desc">
            {cycle.name}
            {(cycle.cycle_no ?? 1) > 1 ? ` · cycle ${cycle.cycle_no}` : ""} · {cycle.status}
            {cycle.protocol ? ` · ${cycle.protocol}` : " · no protocol"}
          </DialogDescription>
        </DialogHeader>

        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          <Tile label="Now" testId="outlook-now">
            {current ? <StageChip stage={current} accent={accent} /> : null}
            {outlook?.week_now != null && outlook.week_now >= 1 && cycle.status !== "Planned" && cycle.status !== "Closed" ? (
              <span className={current ? "ml-2" : ""}>Week {outlook.week_now}</span>
            ) : !current ? (
              <span>{cycle.status === "Planned" ? `Starts ${shortDate(cycle.start_date)}` : cycle.status}</span>
            ) : null}
          </Tile>
          <Tile label="Next" testId="outlook-next">
            {next ? `${next.operation_name}, week ${next.week} · ${shortDate(next.date)}` : outlook ? "Nothing more in the protocol" : "…"}
          </Tile>
          <Tile label="Next cycle" testId="outlook-next-cycle">
            {outlook ? nextCycleText(outlook, cycle) : "…"}
          </Tile>
        </div>
        {outlook?.auto_advance && cycle.status !== "Closed" && (
          <p className="text-[12.5px] text-[var(--sd-muted)]">
            When the cutback task is marked done, this cycle closes and cycle {(cycle.cycle_no ?? 1) + 1} starts that day, ready for its activities.
          </p>
        )}

        {events.length > 0 && (
          <section className="flex flex-col gap-1.5">
            <Label>Key activities</Label>
            <ul data-testid="cycle-key-events" className="divide-y divide-[var(--sd-line-soft)] rounded-[var(--sd-radius-lg)] bg-[var(--sd-bg-soft)] px-3.5 shadow-[var(--sd-shadow-inset)]">
              {events.map((e) => <EventRow key={`${e.cycle_no}-${e.row}`} e={e} today={today} />)}
            </ul>
            {ahead.length > 0 && (
              <>
                <Label className="mt-2">Next cycle (expected)</Label>
                <ul data-testid="cycle-next-events" className="divide-y divide-dashed divide-[var(--sd-line-soft)] rounded-[var(--sd-radius-lg)] border border-dashed border-[var(--sd-line)] px-3.5 text-[var(--sd-muted)]">
                  {ahead.map((e) => <EventRow key={`${e.cycle_no}-${e.row}`} e={e} today={today} />)}
                </ul>
              </>
            )}
          </section>
        )}

        {!!stages?.length && (
          <section className="flex flex-col gap-1.5">
            <Label>Growth stages</Label>
            <ul className="divide-y divide-[var(--sd-line-soft)] rounded-[var(--sd-radius-lg)] bg-[var(--sd-bg-soft)] px-3.5 shadow-[var(--sd-shadow-inset)]" data-testid="cycle-stages">
              {stages.map((s) => (
                <li key={s.stage} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 py-2 text-[13px] tabular-nums">
                  <span className="min-w-0 flex-1 break-words text-[var(--sd-ink)]">{s.stage}{s.is_harvest ? " (harvest)" : ""}</span>
                  <span className="text-[var(--sd-muted)]">{shortDate(s.start)} – {shortDate(s.end)}</span>
                  {s.actual && <span className="rounded-full bg-[var(--sd-alert-ok)] px-2 py-0.5 text-[11px] font-medium text-[var(--sd-sev-moderate)]">Recorded</span>}
                </li>
              ))}
            </ul>
          </section>
        )}
        {stages && !stages.length && !events.length && (
          <p data-testid="cycle-no-timeline" className="text-[13px] text-[var(--sd-quiet)]">
            {cycle.protocol ? "This cycle's variety has no growth stages and its protocol no key activities." : "This cycle has no growth stages and no protocol, so there is nothing to show by week."}
          </p>
        )}

        {canRecord && !!stages?.length && (
          <div className="flex flex-col gap-3">
            <Label>Record when a stage began</Label>
            <div className="flex flex-wrap items-center gap-2">
              <div className="min-w-[10rem] flex-1">
                <Picker label="Stage" value={stage} onChange={setStage} options={stages.map((s) => s.stage)} placeholder="Choose a stage" />
              </div>
              <DatePicker variant="field" value={date} onChange={setDate} aria-label="Stage start date" />
              <Button onClick={() => void record()} disabled={busy || !stage || !date}>
                {busy ? "Saving…" : "Record"}
              </Button>
              {chosen?.actual && (
                <Button variant="outline" onClick={() => void record(true)} disabled={busy}>
                  Clear
                </Button>
              )}
            </div>
          </div>
        )}

        {showCut && cutting && (
          <div data-testid="cut-back-panel" className="flex flex-col gap-2 rounded-[var(--sd-radius-lg)] border border-[var(--sd-line)] p-3">
            <Label>Cut back now</Label>
            <p className="text-[12.5px] text-[var(--sd-muted)]">
              Closes this cycle as cut back on the date and starts cycle {(cycle.cycle_no ?? 1) + 1} that day, so the next generated plan includes it.
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <DatePicker variant="field" value={cutDate} onChange={setCutDate} aria-label="Cutback date" />
              <Button onClick={() => void cut()} disabled={busy || !cutDate || cutDate > today}>
                {busy ? "Saving…" : "Cut back"}
              </Button>
              <Button variant="ghost" onClick={() => setCutting(false)} disabled={busy}>
                Cancel
              </Button>
            </div>
          </div>
        )}

        <div data-testid="cycle-dialog-actions" className="flex flex-col-reverse gap-2 border-t border-[var(--sd-line-soft)] pt-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
          <div className="flex flex-wrap gap-1">
            {onClear && (
              <Button variant="ghost" size="sm" className="text-[var(--sd-muted)]" onClick={onClear}>
                Clear block
              </Button>
            )}
            {onDelete && (
              <Button variant="ghost" size="sm" className="text-[var(--sd-muted)]" onClick={onDelete}>
                Delete
              </Button>
            )}
          </div>
          <div className="flex flex-wrap gap-2 sm:justify-end">
            <Button variant="outline" onClick={onClose}>
              Close
            </Button>
            {onEdit && (
              <Button variant="outline" onClick={onEdit}>
                Edit
              </Button>
            )}
            {showCut && !cutting && (
              <Button variant="outline" onClick={() => setCutting(true)}>
                Cut back now
              </Button>
            )}
            {onRecordDates && <Button onClick={onRecordDates} title="Record flowering and harvest dates">Record dates</Button>}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
