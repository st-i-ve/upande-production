import { useDialogDraft } from "@/hooks/useDialogDraft";
import { DraftBar } from "@/components/DraftBar";
import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, TriangleAlert } from "lucide-react";
import { Bar } from "@/components/Loading";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { changeLines } from "@/lib/cycle-changes";
import { CARRY_LABELS, SplitUnitDialog } from "@/components/blocks/SplitUnitDialog";
import { MergeUnitsDialog } from "@/components/blocks/MergeUnitsDialog";
import { ha, qty } from "@/lib/format";
import {
  approveCycleChange,
  listCycleChanges,
  rejectCycleChange,
  resubmitCycleChange,
  sendBackCycleChange,
  withdrawCycleChange,
  isUnitChange,
  type CycleChangeRequest,
  type UnitChangeRow,
} from "@/lib/cycle-setup-api";
import { isError } from "@/lib/frappe";

const STALE = /changed since/i;

const sources = (r: CycleChangeRequest) => (r.units ?? []).filter((u) => u.role === "Source");
const results = (r: CycleChangeRequest) => (r.units ?? []).filter((u) => u.role === "Result");

/** What the request is about, for titles: the cycle, or the unit(s) a split or merge changes. */
function subject(r: CycleChangeRequest): string {
  if (r.action === "Merge units") return sources(r).map((u) => u.unit_name).join(" + ") || (r.unit ?? "units");
  if (isUnitChange(r) || r.action === "Clear block") return r.payload?.unit ?? r.unit ?? "unit";
  return r.cycle ?? "cycle";
}

const size = (u: UnitChangeRow) => `${ha(u.area_ha)} ha${u.plant_count ? ` · ${qty(u.plant_count)} plants` : ""}`;

/** A split or merge: the old units, the new ones (linked once applied) and how the cycles go across. */
function UnitChangeBody({ r }: { r: CycleChangeRequest }) {
  const carry = r.payload?.cycles;
  const kids = Object.entries(r.payload?.children ?? {});
  return (
    <div className="flex flex-col gap-1 text-[13px] text-[var(--sd-ink)]" data-testid={`unit-change-${r.name}`}>
      <p>
        <span className="text-[var(--sd-muted)]">From:</span> {sources(r).map((u) => `${u.unit_name} (${size(u)})`).join(", ")}
      </p>
      <p>
        <span className="text-[var(--sd-muted)]">Into:</span> {results(r).map((u) => `${u.unit_name} (${size(u)})`).join(", ")}
      </p>
      {r.effective_date && (
        <p>
          <span className="text-[var(--sd-muted)]">Takes effect:</span> {r.effective_date}
        </p>
      )}
      {carry && (
        <p>
          <span className="text-[var(--sd-muted)]">Running cycles:</span>{" "}
          {carry === "move" && r.payload?.move_to ? `moved to ${r.payload.move_to}` : (CARRY_LABELS[carry]?.title ?? carry).toLowerCase()}
        </p>
      )}
      {kids.length > 0 && (
        <p>
          <span className="text-[var(--sd-muted)]">Units inside:</span> {kids.map(([k, v]) => `${k} → ${v}`).join(", ")}
        </p>
      )}
    </div>
  );
}

/** Asks for the note the requester will read. */
function NoteDialog({
  title,
  confirm,
  busy,
  onCancel,
  onConfirm,
  description = "The requester reads this note. The cycle stays as it is.",
  label = "Note for the requester",
  initial = "",
  draftKey,
}: {
  title: string;
  confirm: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: (note: string) => void;
  description?: string;
  label?: string;
  initial?: string;
  draftKey?: string;
}) {
  const [note, setNote] = useState(initial);
  const draft = useDialogDraft({ key: draftKey ?? "", open: true, value: note, setValue: setNote, enabled: !!draftKey });
  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onCancel()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <DraftBar restored={draft.restored} onDiscard={draft.discard} />
        <Textarea aria-label={label} value={note} onChange={(e) => setNote(e.target.value)} rows={4} autoFocus />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button type="button" disabled={!note.trim() || busy} onClick={() => { draft.clear(); onConfirm(note.trim()); }}>
            {confirm}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

/**
 * Cycle change requests. A manager sees every request and approves, sends back or rejects it; anyone else sees
 * their own and withdraws it, or edits and resubmits one that was sent back. The server refuses to apply a change
 * over a value that has moved since the request was made: the card then warns and holds Approve until "Apply anyway"
 * is ticked.
 */
export function CycleChanges({
  crop,
  isManager,
  onChanged,
  onEdit,
  reloadKey = 0,
}: {
  crop: string;
  /** Bump to load the list again (after a resubmit made elsewhere). */
  reloadKey?: number;
  isManager: boolean;
  onChanged: () => void;
  /** Opens the edit form of a request that was sent back (the page owns the dialog). */
  onEdit?: (r: CycleChangeRequest) => void;
}) {
  const toast = useToast();
  const [rows, setRows] = useState<CycleChangeRequest[] | null>(null);
  const [busy, setBusy] = useState<Set<string>>(new Set());
  const [stale, setStale] = useState<Record<string, string>>({});
  const [anyway, setAnyway] = useState<Record<string, boolean>>({});
  const [amend, setAmend] = useState<CycleChangeRequest | null>(null);
  const [unitAmend, setUnitAmend] = useState<CycleChangeRequest | null>(null);
  const [note, setNote] = useState<{ row: CycleChangeRequest; kind: "back" | "reject" } | null>(null);

  const load = useCallback(async () => {
    const r = await listCycleChanges(null, crop);
    if (isError(r)) toast(r.error, "error");
    else setRows((r as { rows: CycleChangeRequest[] }).rows);
  }, [crop, toast]);

  useEffect(() => {
    void load();
  }, [load, reloadKey]);

  async function act(row: CycleChangeRequest, run: () => ReturnType<typeof approveCycleChange>, done: string) {
    setBusy((b) => new Set([...b, row.name]));
    const r = await run();
    setBusy((b) => new Set([...b].filter((k) => k !== row.name)));
    if (isError(r)) {
      if (STALE.test(r.error)) setStale((s) => ({ ...s, [row.name]: r.error }));
      else toast(r.error, "error");
      return false;
    }
    toast(done);
    onChanged();
    await load();
    return true;
  }

  const approve = (row: CycleChangeRequest) =>
    act(row, () => approveCycleChange(row.name, stale[row.name] && anyway[row.name] ? 1 : 0), row.action === "Delete" ? `Cycle ${row.cycle} deleted.` : row.action === "Clear block" ? `${row.payload?.unit ?? "Block"} cleared.` : row.action === "Split unit" ? `${subject(row)} split.` : row.action === "Merge units" ? `${subject(row)} merged.` : `Change to ${row.cycle} applied.`);

  async function confirmNote(text: string) {
    if (!note) return;
    const { row, kind } = note;
    const ok = await act(
      row,
      () => (kind === "back" ? sendBackCycleChange(row.name, text) : rejectCycleChange(row.name, text)),
      kind === "back" ? "Sent back to the requester." : "Request rejected.",
    );
    if (ok) setNote(null);
  }

  if (!rows) {
    return (
      <div className="space-y-3 rounded-[var(--sd-radius-lg)] bg-[var(--sd-card)] p-5 shadow-[var(--sd-shadow-1)]">
        <Bar className="h-5 w-56" />
        <Bar className="h-16 w-full" />
      </div>
    );
  }
  if (!rows.length) {
    return (
      <div className="flex flex-col items-center gap-2 rounded-[var(--sd-radius-lg)] bg-[var(--sd-card)] px-6 py-14 text-center shadow-[var(--sd-shadow-1)]">
        <CheckCircle2 className="h-7 w-7 text-[var(--sd-quiet)]" />
        <h2 className="text-[15px] font-semibold text-[var(--sd-ink)]">No cycle or unit changes</h2>
        <p className="max-w-sm text-[13px] text-[var(--sd-muted)]">
          {isManager ? "When someone asks to change or delete a cycle, or to split or merge a unit, the request lands here." : "Changes you ask for on a cycle or a unit are listed here with their answer."}
        </p>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4" data-testid="cycle-changes">
      {rows.map((r) => {
        const lines = changeLines(r.changes);
        const wait = busy.has(r.name);
        const held = !!stale[r.name] && !anyway[r.name];
        return (
          <article
            key={r.name}
            data-testid={`cycle-change-${r.name}`}
            className="flex flex-col gap-3 rounded-[var(--sd-radius-lg)] bg-[var(--sd-card)] p-5 shadow-[var(--sd-shadow-1)]"
          >
            <header className="flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <h3 className="text-[15px] font-semibold text-[var(--sd-ink)]">
                  {r.action === "Clear block" ? (
                    <>Clear block {r.payload?.unit ?? r.unit}</>
                  ) : isUnitChange(r) ? (
                    <>{r.action === "Split unit" ? "Split" : "Merge"} {subject(r)}</>
                  ) : (
                    <>
                      {r.action === "Delete" ? "Delete" : "Change"} {r.cycle}
                      <span className="text-[var(--sd-muted)]"> · {r.unit ?? "cycle removed"}{r.cycle_title ? ` · ${r.cycle_title}` : ""}</span>
                    </>
                  )}
                </h3>
                <p className="text-[12px] text-[var(--sd-muted)]">Asked by {r.requested_by}</p>
              </div>
              <span className="rounded-full bg-[var(--sd-chip)] px-2 py-0.5 text-[11.5px] text-[var(--sd-muted)]">{r.status}</span>
            </header>
            {isUnitChange(r) ? (
              <UnitChangeBody r={r} />
            ) : r.action === "Clear block" ? (
              <ul className="text-[13px] text-[var(--sd-ink)]">
                <li><span className="text-[var(--sd-muted)]">Block:</span> {r.payload?.unit}</li>
                <li><span className="text-[var(--sd-muted)]">Cleared on:</span> {r.payload?.on_date}</li>
                <li><span className="text-[var(--sd-muted)]">Reason:</span> {r.payload?.reason}</li>
                {r.payload?.note && <li><span className="text-[var(--sd-muted)]">Note:</span> {r.payload.note}</li>}
              </ul>
            ) : r.action === "Delete" ? (
              <p className="text-[13px] text-[var(--sd-ink)]">Delete this cycle.</p>
            ) : (
              <ul className="text-[13px] text-[var(--sd-ink)]">
                {lines.map((l) => (
                  <li key={l.field}>
                    <span className="text-[var(--sd-muted)]">{l.label}:</span> {l.old} → {l.next}
                  </li>
                ))}
              </ul>
            )}
            {r.action !== "Clear block" && r.reason && <p className="text-[13px] text-[var(--sd-muted)]">Reason: {r.reason}</p>}
            {r.review_note && <p className="text-[13px] text-[var(--sd-muted)]">Note: {r.review_note}</p>}
            {!!Number(r.stale) && <p className="text-[12px] text-[var(--sd-muted)]">Applied over a newer value.</p>}

            {isManager && r.status === "Pending" && stale[r.name] && (
              <div role="alert" className="flex flex-col gap-2 rounded-[var(--sd-radius-md)] bg-[var(--sd-alert-warn)] px-3 py-2 text-[12.5px] text-[var(--sd-sev-high)]">
                <span className="flex items-start gap-2">
                  <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  {stale[r.name]}
                </span>
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={!!anyway[r.name]} onChange={(e) => setAnyway((a) => ({ ...a, [r.name]: e.target.checked }))} />
                  Apply anyway
                </label>
              </div>
            )}

            <div className="flex flex-wrap justify-end gap-2">
              {isManager && r.status === "Pending" && (
                <>
                  <Button variant="outline" disabled={wait} onClick={() => setNote({ row: r, kind: "reject" })}>
                    Reject
                  </Button>
                  <Button variant="outline" disabled={wait} onClick={() => setNote({ row: r, kind: "back" })}>
                    Send back
                  </Button>
                  <Button disabled={wait || held} onClick={() => void approve(r)}>
                    Approve
                  </Button>
                </>
              )}
              {!isManager && (r.status === "Pending" || r.status === "Sent Back") && (
                <Button variant="outline" disabled={wait} onClick={() => void act(r, () => withdrawCycleChange(r.name), "Request withdrawn.")}>
                  Withdraw
                </Button>
              )}
              {!isManager && r.status === "Sent Back" && (
                r.action === "Edit" ? (
                  <Button disabled={wait} onClick={() => onEdit?.(r)}>
                    Edit &amp; resubmit
                  </Button>
                ) : isUnitChange(r) ? (
                  <Button disabled={wait} onClick={() => setUnitAmend(r)}>
                    Edit &amp; resubmit
                  </Button>
                ) : (
                  <Button disabled={wait} onClick={() => setAmend(r)}>
                    Resubmit
                  </Button>
                )
              )}
            </div>
          </article>
        );
      })}
      {amend && (
        <NoteDialog
          title={`Resubmit the ${amend.action === "Clear block" ? "clear" : "delete"} request for ${subject(amend)}`}
          description="Change the reason if it needs it. A manager decides again."
          label="Reason for deleting"
          initial={amend.reason ?? ""}
          draftKey={`resubmit-change:${amend.name}`}
          confirm="Resubmit"
          busy={busy.has(amend.name)}
          onCancel={() => setAmend(null)}
          onConfirm={async (t) => {
            if (await act(amend, () => resubmitCycleChange(amend.name, {}, t), "Sent to a manager for approval")) setAmend(null);
          }}
        />
      )}
      {unitAmend && unitAmend.action === "Split unit" && (
        <SplitUnitDialog
          unit={unitAmend.unit ?? sources(unitAmend)[0]?.unit_name ?? ""}
          isManager={false}
          request={unitAmend}
          onClose={() => setUnitAmend(null)}
          onDone={() => {
            onChanged();
            void load();
          }}
        />
      )}
      {unitAmend && unitAmend.action === "Merge units" && (
        <MergeUnitsDialog
          unit={unitAmend.unit ?? sources(unitAmend)[0]?.unit_name ?? ""}
          isManager={false}
          request={unitAmend}
          onClose={() => setUnitAmend(null)}
          onDone={() => {
            onChanged();
            void load();
          }}
        />
      )}
      {note && (
        <NoteDialog
          title={note.kind === "back" ? `Send back the change to ${subject(note.row)}` : `Reject the change to ${subject(note.row)}`}
          description={isUnitChange(note.row) ? "The requester reads this note. The units stay as they are." : undefined}
          confirm={note.kind === "back" ? "Send back" : "Reject"}
          draftKey={`change-${note.kind}:${note.row.name}`}
          busy={busy.has(note.row.name)}
          onCancel={() => setNote(null)}
          onConfirm={(t) => void confirmNote(t)}
        />
      )}
    </div>
  );
}
