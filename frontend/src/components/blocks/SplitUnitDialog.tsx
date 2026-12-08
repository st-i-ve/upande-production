import { useEffect, useMemo, useState } from "react";
import { Plus, X } from "lucide-react";
import { DatePicker } from "@/components/DatePicker";
import { DraftBar } from "@/components/DraftBar";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useDraftFields } from "@/hooks/useDialogDraft";
import {
  resubmitUnitChange,
  splitUnit,
  sumsOk,
  unitChangeInfo,
  type CycleCarry,
  type CycleChangeRequest,
  type UnitChangeInfo,
} from "@/lib/cycle-setup-api";
import { isError } from "@/lib/frappe";
import { ha, qty } from "@/lib/format";
import { cn, todayISO } from "@/lib/utils";

export interface SplitRow {
  unit_name: string;
  area_ha: string;
  plant_count: string;
}

const num = (v: string) => (v.trim() === "" ? 0 : Number(v));

export const CARRY_LABELS: Record<CycleCarry, { title: string; hint: string }> = {
  reopen: { title: "Close and reopen", hint: "Each running cycle closes here and a copy starts on every new unit, with the same variety, protocol and stage, covering the whole new unit." },
  proportional: { title: "Split by share", hint: "As above, but each copy takes the cycle's own area and plants in proportion to the new unit's share." },
  move: { title: "Move to one unit", hint: "The running cycles move, as they are, to the new unit you choose. The others start empty." },
};

export function Pills<T extends string>({ value, options, onChange, label }: { value: T | ""; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-2">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "rounded-full px-3 py-1 text-[12.5px] ring-1 ring-[var(--sd-line)]",
            value === o.value ? "bg-[var(--sd-ink)] text-[var(--sd-card)]" : "bg-[var(--sd-card)] text-[var(--sd-muted)]",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

function defaultRows(unit: string): SplitRow[] {
  return ["A", "B"].map((s) => ({ unit_name: `${unit}-${s}`, area_ha: "", plant_count: "" }));
}

/**
 * Split a unit (a block, bed, triad, zone ...) into two or more new ones. The new units' areas and plants must add
 * up to the old unit's within the tolerance; its running cycles go across as chosen and its child units move under
 * the new unit each is given. The old unit is retired with its history. A manager's split applies at once; anyone
 * else's goes to a manager. With `request` (a split sent back) it edits and resubmits that request.
 */
export function SplitUnitDialog({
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
  const fromRequest = useMemo<SplitRow[] | null>(
    () =>
      request?.units
        ? request.units.filter((u) => u.role === "Result").map((u) => ({ unit_name: u.unit_name, area_ha: String(u.area_ha ?? ""), plant_count: String(u.plant_count ?? "") }))
        : null,
    [request],
  );
  const [rows, setRows] = useState<SplitRow[]>(fromRequest ?? defaultRows(unit));
  const [date, setDate] = useState(request?.effective_date ?? todayISO());
  const [reason, setReason] = useState(request?.reason ?? "");
  const [carry, setCarry] = useState<CycleCarry>(request?.payload?.cycles ?? "reopen");
  const [moveTo, setMoveTo] = useState<number>(() => {
    const i = fromRequest?.findIndex((r) => r.unit_name === request?.payload?.move_to) ?? -1;
    return i >= 0 ? i : 0;
  });
  const [children, setChildren] = useState<Record<string, number>>(() => {
    const out: Record<string, number> = {};
    for (const [k, v] of Object.entries(request?.payload?.children ?? {})) out[k] = Math.max(0, fromRequest?.findIndex((r) => r.unit_name === v) ?? 0);
    return out;
  });
  const [busy, setBusy] = useState(false);
  const draft = useDraftFields({
    key: `split-unit:${request?.name ?? unit}`,
    open: true,
    fields: { rows: [rows, setRows], date: [date, setDate], reason: [reason, setReason], carry: [carry, setCarry] },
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

  const pct = info?.tolerance_pct ?? 0.5;
  const areas = rows.map((r) => num(r.area_ha));
  const plants = rows.map((r) => num(r.plant_count));
  const areaSum = areas.reduce((s, x) => s + x, 0);
  const plantSum = plants.reduce((s, x) => s + x, 0);
  const areaOk = !!info && sumsOk(info.area_ha, areas, pct, 0.001);
  const plantOk = !!info && (!info.plant_count || Math.abs(plantSum - info.plant_count) <= Math.floor((info.plant_count * pct) / 100));
  const names = rows.map((r) => r.unit_name.trim());
  const namesOk = names.every(Boolean) && new Set(names.map((n) => n.toLowerCase())).size === names.length;
  const eachOk = rows.length >= 2 && areas.every((a) => a > 0) && plants.every((p) => Number.isInteger(p) && p >= 0);
  const blocked = !!info?.pending && info.pending !== request?.name;
  const dateOk = !!date && date <= todayISO();
  const ok = !!info && !blocked && namesOk && eachOk && areaOk && plantOk && dateOk && !!reason.trim() && !busy;

  const setRow = (i: number, patch: Partial<SplitRow>) => setRows((rs) => rs.map((r, k) => (k === i ? { ...r, ...patch } : r)));

  function evenly() {
    if (!info) return;
    const n = rows.length;
    const a = Math.floor((info.area_ha / n) * 10000) / 10000;
    const p = Math.floor(info.plant_count / n);
    setRows((rs) =>
      rs.map((r, i) => ({
        ...r,
        area_ha: String(i === n - 1 ? Math.round((info.area_ha - a * (n - 1)) * 10000) / 10000 : a),
        plant_count: info.plant_count ? String(i === n - 1 ? info.plant_count - p * (n - 1) : p) : r.plant_count,
      })),
    );
  }

  async function go() {
    if (!info) return;
    const results = rows.map((r) => ({ unit_name: r.unit_name.trim(), area_ha: num(r.area_ha), plant_count: num(r.plant_count) }));
    const data = {
      results,
      effective_date: date,
      reason: reason.trim(),
      cycles: carry,
      move_to: carry === "move" ? results[moveTo]?.unit_name ?? null : null,
      children: Object.fromEntries(info.children.map((c) => [c.name, results[children[c.name] ?? 0]?.unit_name ?? results[0].unit_name])),
    };
    setBusy(true);
    const r = request ? await resubmitUnitChange(request.name, data, data.reason) : await splitUnit(unit, data);
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    toast(request || !isManager || (r as { pending?: boolean }).pending ? "Sent to a manager for approval" : `${unit} split into ${results.map((x) => x.unit_name).join(", ")}.`);
    draft.clear();
    onDone();
    onClose();
  }

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-h-[92vh] max-w-xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Split {unit}</DialogTitle>
          <DialogDescription>
            {isManager && !request
              ? `Makes new ${unitLabel.toLowerCase()}s from ${unit} and retires it. Its history stays on it.`
              : `A manager decides whether ${unit} is split. Nothing changes until then.`}
          </DialogDescription>
        </DialogHeader>
        <DraftBar restored={draft.restored} onDiscard={draft.discard} />
        {!info ? (
          <p className="text-[13px] text-[var(--sd-muted)]">Loading {unit}…</p>
        ) : (
          <>
            <p className="text-[13px] text-[var(--sd-ink)]" data-testid="split-source">
              {unit}: {ha(info.area_ha)} ha{info.plant_count ? ` · ${qty(info.plant_count)} plants` : ""}
              {info.farm ? ` · ${info.farm}` : ""}
            </p>
            {blocked && (
              <p role="alert" className="text-[12.5px] text-[var(--sd-sev-high)]">
                A split or merge of {unit} is already waiting ({info.pending}).
              </p>
            )}
            <div className="flex flex-col gap-2">
              <div className="flex items-center justify-between">
                <Label>New units</Label>
                <Button type="button" size="sm" variant="ghost" onClick={evenly}>
                  Split evenly
                </Button>
              </div>
              {rows.map((r, i) => (
                <div key={i} className="grid grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1fr)_auto] items-center gap-2">
                  <Input aria-label={`Name of new unit ${i + 1}`} value={r.unit_name} onChange={(e) => setRow(i, { unit_name: e.target.value })} />
                  <Input aria-label={`Area of new unit ${i + 1} (ha)`} inputMode="decimal" placeholder="ha" value={r.area_ha} onChange={(e) => setRow(i, { area_ha: e.target.value })} />
                  <Input aria-label={`Plants of new unit ${i + 1}`} inputMode="numeric" placeholder="plants" value={r.plant_count} onChange={(e) => setRow(i, { plant_count: e.target.value })} />
                  <button
                    type="button"
                    aria-label={`Remove new unit ${i + 1}`}
                    disabled={rows.length <= 2}
                    onClick={() => setRows((rs) => rs.filter((_, k) => k !== i))}
                    className="rounded p-1 text-[var(--sd-quiet)] hover:text-[var(--sd-ink)] disabled:opacity-30"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              ))}
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="self-start"
                onClick={() => setRows((rs) => [...rs, { unit_name: `${unit}-${String.fromCharCode(65 + rs.length)}`, area_ha: "", plant_count: "" }])}
              >
                <Plus className="h-3.5 w-3.5" /> Add a unit
              </Button>
              <p data-testid="split-totals" className={cn("text-[12.5px]", areaOk && plantOk ? "text-[var(--sd-muted)]" : "text-[var(--sd-sev-high)]")}>
                {ha(areaSum)} of {ha(info.area_ha)} ha
                {info.plant_count ? ` · ${qty(plantSum)} of ${qty(info.plant_count)} plants` : ""}
                {areaOk && plantOk ? "" : ` — must add up (within ${pct}%)`}
              </p>
              {!namesOk && <p className="text-[12px] text-[var(--sd-sev-high)]">Give every new unit its own name.</p>}
            </div>

            {info.cycles.length > 0 && (
              <div className="flex flex-col gap-2" data-testid="split-cycles">
                <Label>Running cycles ({info.cycles.length})</Label>
                <ul className="text-[12.5px] text-[var(--sd-muted)]">
                  {info.cycles.map((c) => (
                    <li key={c.name}>
                      {[c.name, c.variety || c.item, c.current_stage, c.status].filter(Boolean).join(" · ")}
                    </li>
                  ))}
                </ul>
                <Pills
                  label="What happens to the running cycles"
                  value={carry}
                  onChange={setCarry}
                  options={(Object.keys(CARRY_LABELS) as CycleCarry[]).map((k) => ({ value: k, label: CARRY_LABELS[k].title }))}
                />
                <p className="text-[12px] text-[var(--sd-muted)]">{CARRY_LABELS[carry].hint}</p>
                {carry === "move" && (
                  <Pills
                    label="Move the cycles to"
                    value={String(moveTo)}
                    onChange={(v) => setMoveTo(Number(v))}
                    options={rows.map((r, i) => ({ value: String(i), label: r.unit_name || `Unit ${i + 1}` }))}
                  />
                )}
              </div>
            )}

            {info.children.length > 0 && (
              <div className="flex flex-col gap-2" data-testid="split-children">
                <Label>Units inside {unit}</Label>
                {info.children.map((c) => (
                  <div key={c.name} className="flex flex-wrap items-center gap-2 text-[13px]">
                    <span className="min-w-[90px] text-[var(--sd-ink)]">{c.name}</span>
                    <Pills
                      label={`New unit for ${c.name}`}
                      value={String(children[c.name] ?? 0)}
                      onChange={(v) => setChildren((m) => ({ ...m, [c.name]: Number(v) }))}
                      options={rows.map((r, i) => ({ value: String(i), label: r.unit_name || `Unit ${i + 1}` }))}
                    />
                  </div>
                ))}
              </div>
            )}

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="su-date">Takes effect on</Label>
              <DatePicker variant="field" id="su-date" value={date} onChange={setDate} max={todayISO()} aria-label="Takes effect on" />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="su-reason">Reason</Label>
              <Textarea id="su-reason" value={reason} onChange={(e) => setReason(e.target.value)} rows={2} placeholder="Why the unit is split" />
            </div>
          </>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button onClick={() => void go()} disabled={!ok}>
            {busy ? "Working…" : request ? "Resubmit" : isManager ? "Split" : "Send split request"}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
