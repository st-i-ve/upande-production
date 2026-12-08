import { useEffect, useMemo, useState } from "react";
import { DatePicker } from "@/components/DatePicker";
import { DraftBar } from "@/components/DraftBar";
import { SearchInput } from "@/components/SearchInput";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useDraftFields } from "@/hooks/useDialogDraft";
import { CARRY_LABELS, Pills } from "@/components/blocks/SplitUnitDialog";
import { mergeUnits, resubmitUnitChange, unitChangeInfo, type CycleChangeRequest, type UnitChangeInfo } from "@/lib/cycle-setup-api";
import { isError } from "@/lib/frappe";
import { ha, qty } from "@/lib/format";
import { cn, matchesQuery, todayISO } from "@/lib/utils";

type MergeCarry = "reopen" | "move";

/**
 * Merge a unit with others of the same section, farm, type and parent into one new unit. Its area and plants are the
 * sum of theirs; the running cycles go across (reopened, keeping their own area, or moved) and child units move under
 * it. The old units are retired with their history. A manager's merge applies at once; anyone else's goes to a
 * manager. With `request` (a merge sent back) it edits and resubmits that request.
 */
export function MergeUnitsDialog({
  unit,
  unitLabel = "Unit",
  isManager,
  request,
  onClose,
  onDone,
}: {
  unit: string;
  unitLabel?: string;
  isManager: boolean;
  request?: CycleChangeRequest | null;
  onClose: () => void;
  onDone: () => void;
}) {
  const toast = useToast();
  const [info, setInfo] = useState<UnitChangeInfo | null>(null);
  const sources = request?.units?.filter((u) => u.role === "Source").map((u) => u.unit ?? u.unit_name) ?? [];
  const [picked, setPicked] = useState<string[]>(sources.filter((s) => s !== unit));
  const [name, setName] = useState(request?.units?.find((u) => u.role === "Result")?.unit_name ?? "");
  const [date, setDate] = useState(request?.effective_date ?? todayISO());
  const [reason, setReason] = useState(request?.reason ?? "");
  const [carry, setCarry] = useState<MergeCarry>(request?.payload?.cycles === "move" ? "move" : "reopen");
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const draft = useDraftFields({
    key: `merge-units:${request?.name ?? unit}`,
    open: true,
    fields: { picked: [picked, setPicked], name: [name, setName], date: [date, setDate], reason: [reason, setReason], carry: [carry, setCarry] },
  });

  useEffect(() => {
    let live = true;
    void unitChangeInfo(unit).then((r) => {
      if (!live) return;
      if (isError(r)) toast(r.error, "error");
      else setInfo(r as UnitChangeInfo);
    });
    return () => {
      live = false;
    };
  }, [unit, toast]);

  const shown = useMemo(() => (info?.candidates ?? []).filter((c) => matchesQuery(c.name, query)), [info, query]);
  const chosen = useMemo(() => (info?.candidates ?? []).filter((c) => picked.includes(c.name)), [info, picked]);
  const area = (info?.area_ha ?? 0) + chosen.reduce((s, c) => s + (c.area_ha || 0), 0);
  const plants = (info?.plant_count ?? 0) + chosen.reduce((s, c) => s + (c.plant_count || 0), 0);
  const blocked = !!info?.pending && info.pending !== request?.name;
  const ok = !!info && !blocked && chosen.length >= 1 && !!name.trim() && !!date && date <= todayISO() && !!reason.trim() && !busy;

  const toggle = (n: string) => setPicked((p) => (p.includes(n) ? p.filter((x) => x !== n) : [...p, n]));

  async function go() {
    const units = [unit, ...chosen.map((c) => c.name)];
    const data = { unit_name: name.trim(), effective_date: date, reason: reason.trim(), cycles: carry };
    setBusy(true);
    const r = request ? await resubmitUnitChange(request.name, { ...data, units }, data.reason) : await mergeUnits(units, data);
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    toast(request || !isManager || (r as { pending?: boolean }).pending ? "Sent to a manager for approval" : `${units.join(", ")} merged into ${data.unit_name}.`);
    draft.clear();
    onDone();
    onClose();
  }

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-h-[92vh] max-w-xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Merge {unit}</DialogTitle>
          <DialogDescription>
            {isManager && !request
              ? `Joins ${unit} and the ${unitLabel.toLowerCase()}s you pick into one new ${unitLabel.toLowerCase()} and retires them. Their history stays on them.`
              : "A manager decides whether these units are merged. Nothing changes until then."}
          </DialogDescription>
        </DialogHeader>
        <DraftBar restored={draft.restored} onDiscard={draft.discard} />
        {!info ? (
          <p className="text-[13px] text-[var(--sd-muted)]">Loading {unit}…</p>
        ) : (
          <>
            {blocked && (
              <p role="alert" className="text-[12.5px] text-[var(--sd-sev-high)]">
                A split or merge of {unit} is already waiting ({info.pending}).
              </p>
            )}
            <div className="flex flex-col gap-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Label>
                  Merge with{info.farm ? ` (${info.farm}` : ""}
                  {info.parent ? `, in ${info.parent}` : ""}
                  {info.farm ? ")" : ""}
                </Label>
                {(info.candidates.length > 8 || !!query) && (
                  <SearchInput size="sm" value={query} onChange={setQuery} placeholder={`Search ${unitLabel.toLowerCase()}s`} className="w-44" />
                )}
              </div>
              {info.candidates.length === 0 ? (
                <p className="text-[13px] text-[var(--sd-muted)]">
                  No other {info.unit_type.toLowerCase()} of this farm{info.parent ? ` in ${info.parent}` : ""} to merge with.
                </p>
              ) : (
                <div className="flex max-h-48 flex-wrap gap-2 overflow-y-auto" role="group" aria-label="Units to merge with">
                  {shown.map((c) => (
                    <button
                      key={c.name}
                      type="button"
                      aria-pressed={picked.includes(c.name)}
                      onClick={() => toggle(c.name)}
                      className={cn(
                        "rounded-full px-3 py-1 text-[12.5px] ring-1 ring-[var(--sd-line)]",
                        picked.includes(c.name) ? "bg-[var(--sd-ink)] text-[var(--sd-card)]" : "bg-[var(--sd-card)] text-[var(--sd-muted)]",
                      )}
                    >
                      {c.name} · {ha(c.area_ha)} ha
                    </button>
                  ))}
                </div>
              )}
              <p data-testid="merge-totals" className="text-[12.5px] text-[var(--sd-muted)]">
                New unit: {ha(area)} ha{plants ? ` · ${qty(plants)} plants` : ""} from {1 + chosen.length} units
              </p>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="mu-name">Name of the new unit</Label>
              <Input id="mu-name" value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            {(info.cycles.length > 0 || chosen.length > 0) && (
              <div className="flex flex-col gap-2">
                <Label>Running cycles</Label>
                <Pills
                  label="What happens to the running cycles"
                  value={carry}
                  onChange={setCarry}
                  options={(["reopen", "move"] as MergeCarry[]).map((k) => ({ value: k, label: CARRY_LABELS[k].title }))}
                />
                <p className="text-[12px] text-[var(--sd-muted)]">
                  {carry === "reopen"
                    ? "Each running cycle closes on its old unit and a copy starts on the new one, with the same variety, protocol and stage and its own area and plants."
                    : "The running cycles move, as they are, to the new unit."}
                </p>
              </div>
            )}
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="mu-date">Takes effect on</Label>
              <DatePicker variant="field" id="mu-date" value={date} onChange={setDate} max={todayISO()} aria-label="Takes effect on" />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="mu-reason">Reason</Label>
              <Textarea id="mu-reason" value={reason} onChange={(e) => setReason(e.target.value)} rows={2} placeholder="Why the units are merged" />
            </div>
          </>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button onClick={() => void go()} disabled={!ok}>
            {busy ? "Working…" : request ? "Resubmit" : isManager ? "Merge" : "Send merge request"}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
