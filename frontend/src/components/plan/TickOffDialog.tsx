import { useEffect, useMemo, useRef, useState } from "react";
import { Plus, Users, X } from "lucide-react";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SearchPicker } from "@/components/ui/search-picker";
import { Textarea } from "@/components/ui/textarea";
import { BlockNotice, OverrideReasonDialog, RuleFlag } from "@/components/rules/RuleParts";
import { ruleFailure, type RuleFailure } from "@/lib/rules";
import { WM_POINTER } from "@/components/WorkManagementBanner";
import { LogProgressDialog } from "@/components/plan/LogProgressDialog";
import { ProgressTimeline } from "@/components/plan/ProgressTimeline";
import { TargetBadge } from "@/components/casuallabourers/TargetBadge";
import { KeyStar, PAST_PLANNED_MESSAGE, PastPlannedBadge, STATUSES, StatusPill } from "@/components/plan/badges";
import { recordTaskWork, type PlanTask, type CasualLabourer } from "@/lib/api";
import { isError } from "@/lib/frappe";
import { listTeams, type ProductionTeam } from "@/lib/labourers-api";
import { q as fmtQty, rowDate as shortDate } from "@/components/plan/fmt";
import { cn, num } from "@/lib/utils";
import { labourLabel, labourWords } from "../../lib/labour-term";

interface EntryRow {
  key: number;
  employee: string;
  qty: string;
}

/**
 * Tick a task off: set its status, and record who did how much. Several casual
 * labourers can be added before saving, one by one or a whole production team at
 * once (its active members on the roster, quantities left to fill in per person);
 * a status-only save (no rows) is fine and creates no work. No pay here: Work
 * Management prices and pays the work.
 */
export function TickOffDialog({
  plan,
  task,
  people,
  onClose,
  onSaved,
  onLogged,
  canLog = true,
  labourInWm = false,
  crop,
  farm,
}: {
  plan: string;
  task: PlanTask;
  people: CasualLabourer[];
  onClose: () => void;
  onSaved: (task: PlanTask) => void;
  /** A progress log was added; the page refreshes the row's "Last log". */
  onLogged?: () => void;
  /** False for viewers and for a task awaiting a manager. */
  canLog?: boolean;
  /** Labour is recorded in Work Management: no crew entry here; status, note and progress logs stay. */
  labourInWm?: boolean;
  /** The task's crop group and farm: which production teams are offered. */
  crop?: string | null;
  farm?: string | null;
}) {
  const [status, setStatus] = useState(task.status || "Open");
  const [rows, setRows] = useState<EntryRow[]>([]);
  const [note, setNote] = useState(task.note ?? "");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [rule, setRule] = useState<RuleFailure | null>(null);
  // the server can say so too (connected since the page loaded)
  const [serverInWm, setServerInWm] = useState(false);
  const inWm = labourInWm || serverInWm;
  const seq = useRef(0);
  const [logging, setLogging] = useState(false);
  const [logsKey, setLogsKey] = useState(0);
  const draft = useDraftFields({
    key: `tick-off:${plan}:${task.name}`,
    open: !task.past_planned, // a read-only past task keeps no draft
    fields: { status: [status, setStatus], rows: [rows, setRows], note: [note, setNote] },
  });

  const [teams, setTeams] = useState<ProductionTeam[]>([]);
  const [teamNote, setTeamNote] = useState<string | null>(null);
  useEffect(() => {
    if (inWm) return;
    let live = true;
    void listTeams({ crop, farm }).then((r) => {
      if (live && !isError(r)) setTeams(r.teams.filter((t) => t.members.length));
    });
    return () => {
      live = false;
    };
  }, [crop, farm, inWm]);
  const teamOptions = useMemo(() => teams.map((t) => ({ value: t.name, label: `${t.team_name} (${t.member_count})`, short: t.team_name })), [teams]);

  /** Add a team's active members who are on the roster and not listed yet, with no quantity. */
  function addTeam(name: string) {
    const team = teams.find((t) => t.name === name);
    if (!team) return;
    const onRoster = new Set(people.map((p) => p.name));
    const listed = new Set(rows.map((r) => r.employee).filter(Boolean));
    const active = team.members.filter((m) => m.active);
    const fresh = active.filter((m) => onRoster.has(m.employee) && !listed.has(m.employee));
    const offRoster = active.filter((m) => !onRoster.has(m.employee)).length;
    setRows((all) => [
      ...all.filter((r) => r.employee || r.qty), // drop blank rows the team fills
      ...fresh.map((m) => ({ key: Date.now() + ++seq.current, employee: m.employee, qty: "" })),
    ]);
    const parts = [
      fresh.length ? `Added ${fresh.length} from ${team.team_name}.` : `Everyone in ${team.team_name} is already listed.`,
      offRoster ? `${offRoster} not on the roster left out.` : "",
    ];
    setTeamNote(parts.filter(Boolean).join(" "));
  }

  const options = useMemo(
    () => people.map((p) => ({ value: p.name, label: p.employee_name || p.name })),
    [people],
  );
  // The day's target for this operation: the person's own override, else the operation's default.
  const targetFor = (employee: string): number | null => {
    const own = people.find((p) => p.name === employee)?.targets?.[task.operation]?.target;
    return own || task.daily_target || null;
  };
  const uom = task.uom ?? "";

  const patch = (key: number, p: Partial<EntryRow>) =>
    setRows((all) => all.map((r) => (r.key === key ? { ...r, ...p } : r)));

  // A row is saved when it names a person; it must carry a quantity (work is per unit, so there are no hours).
  const filled = inWm ? [] : rows.filter((r) => r.employee);
  const bad = filled.some((r) => num(r.qty) <= 0);

  async function save(overrideReason?: string) {
    setBusy(true);
    setFailure(null);
    setRule(null);
    const entries = filled.map((r) => ({ employee: r.employee, qty: num(r.qty) }));
    const r = await recordTaskWork(plan, task.name as string, status, entries, note, null, overrideReason ?? null);
    setBusy(false);
    if (isError(r)) {
      const rf = ruleFailure(r);
      if (rf) setRule(rf);
      else setFailure(r.error);
      if ((r as { labour_in_work_management?: boolean }).labour_in_work_management) {
        setServerInWm(true);
        setRows([]);
      }
      return;
    }
    draft.clear();
    onSaved(r.task);
  }

  const title = (
    <DialogTitle>
      {task.is_key && <KeyStar className="mr-1.5" />}
      {task.operation_name}
    </DialogTitle>
  );

  // Generated for a past week: a read-only record. No status, crew, note or progress log; the server refuses them too.
  if (task.past_planned) {
    return (
      <Dialog open onOpenChange={(o) => !o && onClose()}>
        <DialogContent className="max-w-xl" aria-describedby="tick-desc">
          <DialogHeader>
            {title}
            <DialogDescription id="tick-desc">
              {task.unit} · due {shortDate(task.due_date)} · planned {fmtQty(task.planned_qty)} {uom}
            </DialogDescription>
          </DialogHeader>
          <p role="note" data-testid="tick-past-note" className="flex flex-wrap items-center gap-2 rounded-[var(--sd-radius)] bg-[var(--sd-bg-soft)] px-3 py-2 text-[13px] text-[var(--sd-ink)]">
            <PastPlannedBadge />
            {PAST_PLANNED_MESSAGE}
          </p>
          {task.note && <p className="whitespace-pre-line text-[13px] text-[var(--sd-muted)]">{task.note}</p>}
          {task.name && <ProgressTimeline plan={plan} task={task.name} refreshKey={logsKey} />}
          <div className="flex items-center justify-between gap-3">
            <StatusPill status={task.status} />
            <Button variant="outline" onClick={onClose}>
              Close
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    );
  }

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-xl" aria-describedby="tick-desc">
        <DialogHeader>
          {title}
          <DialogDescription id="tick-desc">
            {task.unit} · due {shortDate(task.due_date)} · planned {fmtQty(task.planned_qty)} {uom}, done{" "}
            {fmtQty(task.done_qty)} {uom}
          </DialogDescription>
        </DialogHeader>
        <DraftBar restored={draft.restored} onDiscard={draft.discard} />

        {task.rule_status && task.rule_status !== "OK" && (
          <div className="flex items-start gap-2 rounded-[var(--sd-radius)] bg-[var(--sd-amber-bg)] px-3 py-2 text-[12.5px] text-[var(--sd-ink)]">
            <RuleFlag status={task.rule_status} />
            <span className="whitespace-pre-line">{[task.rule_notes, task.override_reason ? `Reason given: ${task.override_reason}` : ""].filter(Boolean).join("\n")}</span>
          </div>
        )}

        <div className="flex flex-col gap-1.5">
          <Label>Status</Label>
          <div role="radiogroup" aria-label="Status" className="flex flex-wrap gap-1 rounded-full bg-[var(--sd-bg-soft)] p-1 shadow-[var(--sd-shadow-inset)]">
            {STATUSES.map((s) => (
              <button
                key={s}
                type="button"
                role="radio"
                aria-checked={status === s}
                onClick={() => setStatus(s)}
                className={cn(
                  "h-8 flex-1 whitespace-nowrap rounded-full px-3 text-[12.5px] font-medium transition-colors",
                  status === s
                    ? "bg-[var(--sd-card)] text-[var(--sd-ink)] shadow-[var(--sd-shadow-1)]"
                    : "text-[var(--sd-muted)] hover:text-[var(--sd-ink)]",
                )}
              >
                {s}
              </button>
            ))}
          </div>
        </div>

        {task.work.length > 0 && (
          <div className="flex flex-col gap-1.5">
            <Label>Recorded so far</Label>
            <ul className="divide-y divide-[var(--sd-line-soft)] rounded-[var(--sd-radius-lg)] bg-[var(--sd-bg-soft)] px-3.5 shadow-[var(--sd-shadow-inset)]">
              {task.work.map((w) => (
                <li key={w.name} className="flex items-center gap-3 py-2 text-[13px] tabular-nums">
                  <span className="min-w-0 flex-1 truncate text-[var(--sd-ink)]">{w.employee_name || w.employee}</span>
                  <span className="text-[var(--sd-muted)]">
                    {fmtQty(w.qty)} {uom}
                  </span>
                  <TargetBadge className="w-28 text-right text-[12.5px]" target={w.target} actual={w.day_qty} met={w.target_met} uom={w.target_uom} />
                </li>
              ))}
            </ul>
          </div>
        )}

        {inWm ? (
          <p role="note" data-testid="tick-wm-note" className="rounded-[var(--sd-radius)] bg-[var(--sd-alert-info)] px-3 py-2 text-[13px] text-[var(--sd-ink)]">
            {WM_POINTER} Who did the work and how much is recorded there; set the status and note here.
          </p>
        ) : (
        <div className="flex flex-col gap-2">
          <Label>Add {labourWords().plural}</Label>
          {rows.map((r) => {
            return (
              <div key={r.key} className="flex items-center gap-2" data-testid="entry-row">
                <div className="min-w-0 flex-1">
                  <SearchPicker
                    value={r.employee}
                    options={options}
                    onChange={(v) => patch(r.key, { employee: v })}
                    placeholder="Choose a person"
                    label={labourLabel().singular}
                  />
                </div>
                <Input
                  inputMode="decimal"
                  aria-label={`Quantity${uom ? ` (${uom})` : ""}`}
                  placeholder={uom || "Qty"}
                  className="w-20 tabular-nums"
                  value={r.qty}
                  onChange={(e) => patch(r.key, { qty: e.target.value })}
                />
                <span
                  className="w-24 shrink-0 text-[12px] tabular-nums text-[var(--sd-muted)]"
                  data-testid="entry-target"
                >
                  {(() => {
                    const t = targetFor(r.employee);
                    return t ? `target ${fmtQty(t)}${uom ? ` ${uom}` : ""}` : "";
                  })()}
                </span>
                <button
                  type="button"
                  aria-label="Remove"
                  className="shrink-0 rounded-full p-1 text-[var(--sd-quiet)] hover:text-[var(--sd-sev-critical)]"
                  onClick={() => setRows((all) => all.filter((x) => x.key !== r.key))}
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            );
          })}
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setRows((all) => [...all, { key: Date.now() + ++seq.current, employee: "", qty: "" }])}
            >
              <Plus className="h-3.5 w-3.5" /> Add {labourWords().singular}
            </Button>
            {teams.length > 0 && (
              <div className="flex w-60 items-center gap-1.5" data-testid="add-team">
                <Users className="h-4 w-4 shrink-0 text-[var(--sd-quiet)]" />
                <SearchPicker value="" options={teamOptions} onChange={addTeam} placeholder="Add production team" label="Add production team" />
              </div>
            )}
          </div>
          {teamNote && <p role="status" className="text-[12px] text-[var(--sd-muted)]">{teamNote}</p>}
          {bad && <p className="text-[12px] text-[var(--sd-amber)]">Give each person the quantity they did.</p>}
        </div>
        )}

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="tick-note">Note</Label>
          <Textarea id="tick-note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Anything the next shift should know" />
        </div>

        {task.name && (
          <div className="flex flex-col gap-1.5">
            <div className="flex items-center justify-between gap-3">
              <Label>Progress log</Label>
              <Button type="button" variant="outline" size="sm" disabled={!canLog} onClick={() => setLogging(true)}>
                Log progress
              </Button>
            </div>
            <ProgressTimeline plan={plan} task={task.name} refreshKey={logsKey} />
          </div>
        )}

        {rule?.status === "Block" && <BlockNotice breaches={rule.breaches} />}
        {failure && (
          <p role="alert" className="rounded-[var(--sd-radius)] bg-[var(--sd-alert-error)] px-3 py-2 text-[13px] text-[var(--sd-ink)]">
            {failure}
          </p>
        )}

        <div className="flex items-center justify-between gap-3">
          <StatusPill status={task.status} />
          <div className="flex gap-2">
            <Button variant="outline" onClick={onClose} disabled={busy}>
              Cancel
            </Button>
            <Button onClick={() => void save()} disabled={busy || bad || rule?.status === "Block"}>
              {busy ? "Saving…" : "Save"}
            </Button>
          </div>
        </div>
      </DialogContent>
      {logging && task.name && (
        <LogProgressDialog
          plan={plan}
          task={task}
          onClose={() => setLogging(false)}
          onLogged={() => {
            setLogging(false);
            onLogged?.();
            setLogsKey((k) => k + 1);
          }}
        />
      )}
      {rule?.status === "Warn" && (
        <OverrideReasonDialog breaches={rule.breaches} busy={busy} onCancel={() => setRule(null)} onConfirm={(reason) => void save(reason)} />
      )}
    </Dialog>
  );
}
