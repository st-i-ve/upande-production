import { useEffect, useMemo, useState } from "react";
import { Plus, X } from "lucide-react";
import { useDraftFields } from "@/hooks/useDialogDraft";
import { DraftBar } from "@/components/DraftBar";
import { DatePicker } from "@/components/DatePicker";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Picker } from "@/components/ui/picker";
import { SearchPicker } from "@/components/ui/search-picker";
import { entryOptions, harvestWhat, recordHarvest, type EntryCycle, type EntryOptions, type RecordHarvestInput } from "@/lib/harvest-api";
import { isError } from "@/lib/frappe";
import { cn, todayISO } from "@/lib/utils";

type Line = { harvestor: string; n: string };

const capital = (s: string) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const num = (s: string) => (s.trim() === "" ? 0 : Number(s));

function Field({ label, htmlFor, hint, children }: { label: string; htmlFor?: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={htmlFor}>{label}</Label>
      {children}
      {hint && <span className="text-[11.5px] text-[var(--sd-quiet)]">{hint}</span>}
    </div>
  );
}

/**
 * Record a harvest by entry: for a block (farm and block filters), its running cycle and the day, the number of
 * containers of a crop harvested in containers (crates, buckets, bunches: the crop's property) or the weighed
 * quantity of any other crop, in total or per picker, optionally for a team. Saving posts the Harvest Batch, its
 * Harvesting stock entry, the Production Harvest and, with built-in labour, the pickers' work drafts.
 */
export function RecordHarvestDialog({
  crop,
  defaultFarm = "",
  defaultBlock = "",
  onClose,
  onSaved,
}: {
  /** The section (Production Section) whose blocks are offered. */
  crop: string;
  defaultFarm?: string;
  defaultBlock?: string;
  onClose: () => void;
  onSaved?: () => void;
}) {
  const toast = useToast();
  const [opts, setOpts] = useState<EntryOptions | null>(null);
  const [farm, setFarm] = useState(defaultFarm);
  const [block, setBlock] = useState(defaultBlock);
  const [cycle, setCycle] = useState("");
  const [date, setDate] = useState(todayISO());
  const [perPicker, setPerPicker] = useState(false);
  const [total, setTotal] = useState("");
  const [picker, setPicker] = useState("");
  const [team, setTeam] = useState("");
  const [lines, setLines] = useState<Line[]>([{ harvestor: "", n: "" }]);
  const [store, setStore] = useState("");
  const [busy, setBusy] = useState(false);
  const draft = useDraftFields({
    key: `record-harvest:${crop}:${defaultBlock}`,
    open: true,
    enabled: !!opts,
    fields: {
      farm: [farm, setFarm], block: [block, setBlock], cycle: [cycle, setCycle], date: [date, setDate],
      perPicker: [perPicker, setPerPicker], total: [total, setTotal], picker: [picker, setPicker], team: [team, setTeam],
      lines: [lines, setLines], store: [store, setStore],
    },
  });

  useEffect(() => {
    let live = true;
    void entryOptions(crop).then((r) => {
      if (!live) return;
      if (isError(r)) {
        toast(r.error, "error");
        return;
      }
      setOpts(r as EntryOptions);
    });
    return () => {
      live = false;
    };
  }, [crop, toast]);

  const blocks = useMemo(() => (opts?.blocks ?? []).filter((b) => !farm || b.farm === farm), [opts, farm]);
  const chosen = useMemo(() => (opts?.blocks ?? []).find((b) => b.name === block) ?? null, [opts, block]);
  const cyc: EntryCycle | null = chosen?.cycles.find((c) => c.cycle === cycle) ?? chosen?.cycles[0] ?? null;

  // A block from another farm is dropped when the farm changes; the block's newest cycle is the default.
  useEffect(() => {
    if (opts && block && !blocks.some((b) => b.name === block)) setBlock("");
  }, [opts, blocks, block]);
  useEffect(() => {
    if (chosen && !chosen.cycles.some((c) => c.cycle === cycle)) setCycle(chosen.cycles[0]?.cycle ?? "");
  }, [chosen, cycle]);
  useEffect(() => {
    if (opts && !store) setStore(opts.default_store || "");
  }, [opts, store]);

  const weighed = !!cyc?.weighed;
  const unitWord = cyc ? (weighed ? cyc.harvest_uom || "Kg" : cyc.container_label) : "";
  const single = (cyc?.container ?? "").toLowerCase();
  const amountLabel = cyc ? (weighed ? `Quantity (${unitWord})` : capital(unitWord)) : "Quantity";
  const pickerOptions = useMemo(() => (opts?.pickers ?? []).map((p) => ({ value: p.name, label: p.employee_name })), [opts]);
  const teamOptions = useMemo(
    () =>
      (opts?.teams ?? [])
        .slice()
        .sort((a, b) => Number(b.unit === block) - Number(a.unit === block))
        .map((t) => ({ value: t.name, label: `Team ${t.team_number}${t.members.length ? ` · ${t.members.length} pickers` : ""}` })),
    [opts, block],
  );

  const filled = lines.filter((l) => l.harvestor && num(l.n) > 0);
  const amount = perPicker ? filled.reduce((s, l) => s + num(l.n), 0) : num(total);
  const wholeOk = weighed || (perPicker ? filled.every((l) => Number.isInteger(num(l.n))) : Number.isInteger(amount));
  const estimate = cyc ? (weighed ? amount : amount * (cyc.content_per_container ?? 0)) : 0;
  const dateOk = !!date && date <= todayISO();
  const ok = !!cyc && !!block && dateOk && amount > 0 && wholeOk && !busy && (!perPicker || filled.length > 0);

  async function save() {
    if (!cyc) return;
    const data: RecordHarvestInput = { unit: block, cycle: cyc.cycle, harvest_date: date, warehouse: store || null, team: team || null };
    if (perPicker) data.rows = filled.map((l) => (weighed ? { harvestor: l.harvestor, qty: num(l.n) } : { harvestor: l.harvestor, containers: num(l.n) }));
    else {
      if (weighed) data.qty = amount;
      else data.containers = amount;
      data.harvestor = picker || null;
    }
    setBusy(true);
    const r = await recordHarvest(data);
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    toast(`Harvest recorded: ${harvestWhat({ container: r.container, containers: r.containers, qty: r.estimated_qty, uom: r.uom })} from ${block}.`);
    draft.clear();
    onSaved?.();
    onClose();
  }

  const setLine = (i: number, next: Partial<Line>) => setLines((ls) => ls.map((l, j) => (j === i ? { ...l, ...next } : l)));

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>Record harvest</DialogTitle>
          <DialogDescription>
            What was picked on a block on one day. It is received into the store at the estimate and counts as the
            block&apos;s harvest.
          </DialogDescription>
        </DialogHeader>
        <DraftBar restored={draft.restored} onDiscard={draft.discard} />
        {!opts ? (
          <p className="text-[13px] text-[var(--sd-muted)]">Loading the blocks…</p>
        ) : !opts.blocks.length ? (
          <p className="text-[13px] text-[var(--sd-muted)]">No block of {crop} has a running cycle to harvest.</p>
        ) : (
          <>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Farm" htmlFor="rh-farm">
                <Picker id="rh-farm" label="Farm" value={farm} onChange={setFarm} clearable clearLabel="All farms" placeholder="All farms"
                  options={opts.farms.map((f) => ({ value: f.name, label: f.label }))} />
              </Field>
              <Field label="Block" htmlFor="rh-block">
                <Picker id="rh-block" label="Block" value={block} onChange={setBlock} placeholder="Pick a block"
                  options={blocks.map((b) => ({ value: b.name, label: farm || opts.farms.length < 2 ? b.label : `${b.farm} · ${b.label}` }))} />
              </Field>
              {chosen && chosen.cycles.length > 1 && (
                <Field label="Cycle" htmlFor="rh-cycle">
                  <Picker id="rh-cycle" label="Cycle" value={cyc?.cycle ?? ""} onChange={setCycle}
                    options={chosen.cycles.map((c) => ({ value: c.cycle, label: `${c.label} (${c.cycle})` }))} />
                </Field>
              )}
              <Field label="Harvested on" htmlFor="rh-date">
                <DatePicker variant="field" id="rh-date" value={date} onChange={setDate} max={todayISO()} aria-label="Harvested on" />
              </Field>
            </div>

            {cyc && (
              <>
                <div className="flex flex-wrap items-center gap-2">
                  {[
                    { on: false, label: "In total" },
                    { on: true, label: "Per picker" },
                  ].map((m) => (
                    <button
                      key={m.label}
                      type="button"
                      aria-pressed={perPicker === m.on}
                      onClick={() => setPerPicker(m.on)}
                      className={cn(
                        "rounded-full px-3 py-1 text-[12.5px] ring-1 ring-[var(--sd-line)]",
                        perPicker === m.on ? "bg-[var(--sd-ink)] text-[var(--sd-card)]" : "bg-[var(--sd-card)] text-[var(--sd-muted)]",
                      )}
                    >
                      {m.label}
                    </button>
                  ))}
                  <span className="text-[12px] text-[var(--sd-quiet)]">
                    {cyc.label} ·{" "}
                    {weighed ? `weighed in ${unitWord}` : `${cyc.content_per_container ?? "?"} ${cyc.harvest_uom ?? ""} per ${single}`}
                  </span>
                </div>

                {!perPicker ? (
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Field label={amountLabel} htmlFor="rh-total">
                      <Input id="rh-total" type="number" min={0} step={weighed ? "any" : 1} inputMode={weighed ? "decimal" : "numeric"}
                        value={total} onChange={(e) => setTotal(e.target.value)} />
                    </Field>
                    <Field label="Picker" htmlFor="rh-picker" hint="Optional. With none, the team's pickers share it.">
                      <SearchPicker id="rh-picker" label="Picker" value={picker} onChange={setPicker} options={pickerOptions} placeholder="Nobody in particular" />
                    </Field>
                  </div>
                ) : (
                  <div className="flex flex-col gap-2" data-testid="picker-lines">
                    {lines.map((l, i) => (
                      <div key={i} className="grid grid-cols-[minmax(0,1fr)_8rem_auto] items-end gap-2">
                        <Field label={i === 0 ? "Picker" : ""}>
                          <SearchPicker label={`Picker ${i + 1}`} value={l.harvestor} onChange={(v) => setLine(i, { harvestor: v })} options={pickerOptions} placeholder="Pick a person" />
                        </Field>
                        <Field label={i === 0 ? amountLabel : ""}>
                          <Input aria-label={`${amountLabel} ${i + 1}`} type="number" min={0} step={weighed ? "any" : 1}
                            value={l.n} onChange={(e) => setLine(i, { n: e.target.value })} />
                        </Field>
                        <Button variant="ghost" size="sm" aria-label={`Remove picker ${i + 1}`} disabled={lines.length === 1}
                          onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}>
                          <X className="h-4 w-4" />
                        </Button>
                      </div>
                    ))}
                    <div>
                      <Button variant="outline" size="sm" onClick={() => setLines((ls) => [...ls, { harvestor: "", n: "" }])}>
                        <Plus className="h-4 w-4" /> Add picker
                      </Button>
                    </div>
                  </div>
                )}

                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="Team" htmlFor="rh-team" hint="Optional: who picked.">
                    <Picker id="rh-team" label="Team" value={team} onChange={setTeam} clearable clearLabel="No team" placeholder="No team" options={teamOptions} />
                  </Field>
                  <Field label="Received into" htmlFor="rh-store">
                    <Picker id="rh-store" label="Received into" value={store} onChange={setStore} placeholder="Pick a store"
                      options={opts.stores.map((s) => ({ value: s.name, label: s.label }))} />
                  </Field>
                </div>

                <div data-testid="harvest-estimate" className="rounded-[var(--sd-radius-md)] bg-[var(--sd-bg-soft)] px-3 py-2 text-[13px] text-[var(--sd-ink)]">
                  {amount > 0
                    ? `${weighed ? "" : `${amount} ${amount === 1 ? single : unitWord} ≈ `}${Number(estimate.toFixed(3))} ${cyc.harvest_uom ?? ""} received${store ? ` into ${store}` : ""}.`
                    : `Enter the ${weighed ? "quantity" : unitWord} picked.`}
                  {!wholeOk && <span className="block text-[12px] text-[var(--sd-sev-high)]">Count whole {unitWord}.</span>}
                </div>
              </>
            )}
            {!dateOk && <p className="text-[12px] text-[var(--sd-sev-high)]">Pick a day up to today.</p>}
          </>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button onClick={() => void save()} disabled={!ok}>
            {busy ? "Recording…" : "Record harvest"}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
