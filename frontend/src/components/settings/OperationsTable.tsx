import { useEffect, useRef, useState } from "react";
import { Plus } from "lucide-react";
import { FilterSelect } from "@/components/FilterSelect";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { CheckCircle } from "@/components/ui/check-circle";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { saveOperation, type Row } from "@/lib/api";
import { isError } from "@/lib/frappe";
import { qty } from "@/lib/format";
import { cn, matchesQuery } from "@/lib/utils";

/** Operation categories: the same list the activity rules use. */
export const CATEGORIES: string[] = ["Spraying", "Weeding", "Fertilising", "Irrigation", "Harvesting", "Pruning", "Feeding", "Other"];

/** Activity types of a Field Operation; the protocol tables pick from these. */
export const ACTIVITY_TYPES = ["Capital", "Planting", "Key activity", "Cultural", "Harvesting", "Uprooting"] as const;
const NO_COLOUR = "#9aa5a0";

interface Draft {
  key: string;
  name?: string;
  operation_name: string;
  category: string;
  work_uom: string;
  /** Rate per unit of the work unit: a yardstick for the earned-against-paid view, never pay. */
  default_rate: string;
  daily_target: string;
  target_uom: string;
  is_harvest: boolean;
  activity_type: string;
  color: string;
  /** The crops it is kept for; empty: every crop in the group. */
  field_crops: string[];
}

export interface CropChoice {
  value: string;
  label: string;
}

function toDraft(r: Row): Draft {
  return {
    key: String(r.name),
    name: String(r.name),
    operation_name: String(r.operation_name ?? ""),
    category: String(r.category ?? ""),
    work_uom: String(r.work_uom ?? ""),
    default_rate: r.default_rate ? String(r.default_rate) : "",
    daily_target: r.daily_target ? String(r.daily_target) : "",
    target_uom: String(r.target_uom ?? ""),
    is_harvest: !!Number(r.is_harvest ?? 0),
    activity_type: String(r.activity_type ?? "Cultural"),
    color: String(r.color ?? ""),
    field_crops: Array.isArray(r.field_crops) ? (r.field_crops as string[]) : [],
  };
}

const same = (a: Draft, b: Draft) =>
  a.operation_name === b.operation_name &&
  a.category === b.category &&
  a.work_uom === b.work_uom &&
  a.default_rate === b.default_rate &&
  a.daily_target === b.daily_target &&
  a.target_uom === b.target_uom &&
  a.is_harvest === b.is_harvest &&
  a.activity_type === b.activity_type &&
  a.color === b.color &&
  a.field_crops.join("|") === b.field_crops.join("|");

const cropsText = (crops: string[], choices: CropChoice[]) =>
  crops.length ? crops.map((c) => choices.find((x) => x.value === c)?.label ?? c).join(", ") : "All crops";

/** Which crops of the group an operation is for; none ticked means all of them. */
function CropsPicker({ value, choices, onChange, name }: { value: string[]; choices: CropChoice[]; onChange: (v: string[]) => void; name: string }) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button size="sm" variant="outline" className="h-8 max-w-[12rem] justify-start truncate rounded-full px-3 text-[12px] font-normal" aria-label={`Crops for ${name || "new operation"}`}>
          <span className="truncate">{cropsText(value, choices)}</span>
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-60">
        <p className="mb-2 text-[11.5px] text-[var(--sd-muted)]">Tick the crops this is done on. None ticked: every crop.</p>
        <ul className="flex flex-col gap-1.5">
          {choices.map((c) => (
            <li key={c.value} className="flex items-center gap-2 text-[13px]">
              <CheckCircle
                label={c.label}
                checked={value.includes(c.value)}
                onCheckedChange={(on) => onChange(on ? [...value, c.value] : value.filter((x) => x !== c.value))}
              />
              {c.label}
            </li>
          ))}
        </ul>
      </PopoverContent>
    </Popover>
  );
}

const TH = "px-3 py-2.5 font-medium";

/** "KES 2.50 / Kg", or a dash when there is no rate. */
export function rateText(rate: string | number | null | undefined, uom?: string): string {
  const n = Number(rate);
  if (!rate || !Number.isFinite(n) || n <= 0) return "—";
  return `KES ${qty(n, 2)}${uom ? ` / ${uom}` : ""}`;
}

/**
 * Operations: work unit, rate per unit, daily target and type. Editable inline when `canEdit`, one Save
 * per row; read-only text otherwise. The rate is a yardstick (what a unit of the work is worth), used only to
 * set the work done beside what was paid; pay itself is made in HR / Work Management. The rate column shows
 * only to viewers who may see pay (`canSeePay`).
 */
export function OperationsTable({
  crop,
  rows,
  canEdit,
  onSaved,
  query = "",
  category = "",
  cropChoices = [],
  canSeePay = false,
}: {
  /** The viewer may see money: shows (and, with canEdit, edits) the rate per unit. */
  canSeePay?: boolean;
  /** The crops in the group; with more than one, each operation can be kept for some of them. */
  cropChoices?: CropChoice[];
  query?: string;
  category?: string;
  crop: string;
  rows: Row[];
  canEdit: boolean;
  onSaved: () => void;
}) {
  const toast = useToast();
  const [drafts, setDrafts] = useState<Draft[]>(() => rows.map(toDraft));
  const [fresh, setFresh] = useState<Draft[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const counter = useRef(0);

  // A re-read from the server replaces the saved rows; unsaved new rows stay.
  useEffect(() => setDrafts(rows.map(toDraft)), [rows]);

  const base = new Map(rows.map((r) => [String(r.name), toDraft(r)]));

  const patch = (key: string, p: Partial<Draft>) => {
    const f = (list: Draft[]) => list.map((d) => (d.key === key ? { ...d, ...p } : d));
    setDrafts(f);
    setFresh(f);
  };

  const add = () => {
    counter.current += 1;
    setFresh((f) => [
      { key: `new-${counter.current}`, operation_name: "", category: "Other", work_uom: "", default_rate: "", daily_target: "", target_uom: "", is_harvest: false, activity_type: "Cultural", color: "", field_crops: [] },
      ...f,
    ]);
  };

  async function save(d: Draft) {
    setBusy(d.key);
    const payload: Row = {
      crop,
      operation_name: d.operation_name.trim(),
      category: d.category || undefined,
      work_uom: d.work_uom.trim() || undefined,
      is_harvest: d.is_harvest ? 1 : 0,
      activity_type: d.activity_type || "Cultural",
      color: d.color || undefined,
    };
    if (pickCrops) payload.field_crops = d.field_crops;
    // A rate per unit is a yardstick only; blank clears it.
    if (canSeePay) payload.default_rate = d.default_rate === "" ? 0 : Number(d.default_rate);
    // A daily target is a yardstick for casual labour; blank clears it.
    payload.daily_target = d.daily_target === "" ? 0 : Number(d.daily_target);
    payload.target_uom = d.target_uom.trim() || undefined;
    if (d.name) payload.name = d.name;
    const r = await saveOperation(payload);
    setBusy(null);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    toast(`Saved ${d.operation_name.trim()}.`);
    if (!d.name) setFresh((f) => f.filter((x) => x.key !== d.key));
    onSaved();
  }

  const pickCrops = cropChoices.length > 1;
  const everything = [...fresh, ...drafts];
  // New (unsaved) rows always show so a filter never hides what is being typed.
  const all = everything.filter(
    (d) => !d.name || ((!query || matchesQuery(`${d.operation_name} ${d.category} ${d.work_uom}`, query)) && (!category || d.category === category)),
  );
  const nothingMatches = everything.length > 0 && all.length === 0;
  const emptyText = nothingMatches ? "No activities match these filters." : "No operations defined for this crop yet.";

  if (!canEdit) {
    return all.length === 0 ? (
      <p className="px-1 py-6 text-center text-[13px] text-[var(--sd-muted)]">{emptyText}</p>
    ) : (
      <div className="overflow-x-auto rounded-[var(--sd-radius-lg)] border border-[var(--sd-line)]">
        <table className="w-full min-w-[48rem] text-[13px]">
          <thead>
            <tr className="border-b border-[var(--sd-line)] text-left text-[11px] uppercase tracking-[0.1em] text-[var(--sd-quiet)]">
              <th className={TH}>Operation</th>
              <th className={TH}>Type</th>
              <th className={TH}>Colour</th>
              <th className={TH}>Category</th>
              <th className={TH}>Work unit</th>
              {canSeePay && <th className={`${TH} text-right`}>Rate per unit</th>}
              <th className={`${TH} text-right`}>Daily target</th>
              <th className={TH}>Harvest</th>
              {pickCrops && <th className={TH}>Crops</th>}
            </tr>
          </thead>
          <tbody>
            {all.map((d) => (
              <tr key={d.key} className="border-b border-[var(--sd-line-soft)] last:border-0">
                <td className="px-3 py-2.5 font-medium text-[var(--sd-ink)]">{d.operation_name}</td>
                <td className="px-3 py-2.5 text-[var(--sd-muted)]">{d.activity_type}</td>
                <td className="px-3 py-2.5">
                  {d.color ? <span aria-label={`Colour ${d.color}`} className="inline-block h-4 w-4 rounded-full border border-[var(--sd-line)]" style={{ background: d.color }} /> : "—"}
                </td>
                <td className="px-3 py-2.5 text-[var(--sd-muted)]">{d.category || "—"}</td>
                <td className="px-3 py-2.5 text-[var(--sd-muted)]">{d.work_uom || "—"}</td>
                {canSeePay && <td className="px-3 py-2.5 text-right tabular-nums text-[var(--sd-muted)]">{rateText(d.default_rate, d.work_uom)}</td>}
                <td className="px-3 py-2.5 text-right tabular-nums text-[var(--sd-muted)]">
                  {d.daily_target ? `${d.daily_target} ${d.target_uom || d.work_uom}`.trim() : "—"}
                </td>
                <td className="px-3 py-2.5 text-[var(--sd-muted)]">{d.is_harvest ? "Yes" : "No"}</td>
                {pickCrops && <td className="px-3 py-2.5 text-[var(--sd-muted)]">{cropsText(d.field_crops, cropChoices)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex justify-end">
        <Button size="sm" className="rounded-full" onClick={add}>
          <Plus className="h-4 w-4" /> Add operation
        </Button>
      </div>
      {all.length === 0 ? (
        <p className="px-1 py-6 text-center text-[13px] text-[var(--sd-muted)]">{emptyText}</p>
      ) : (
        <div className="overflow-x-auto rounded-[var(--sd-radius-lg)] border border-[var(--sd-line)]">
          <table className={cn("w-full text-[13px]", canSeePay ? "min-w-[76rem]" : "min-w-[68rem]")}>
            <thead>
              <tr className="border-b border-[var(--sd-line)] text-left text-[11px] uppercase tracking-[0.1em] text-[var(--sd-quiet)]">
                <th className={TH}>Operation</th>
                <th className={TH}>Type</th>
                <th className={TH}>Colour</th>
                <th className={TH}>Category</th>
                <th className={TH}>Work unit</th>
                {canSeePay && <th className={`${TH} text-right`}>Rate per unit (KES)</th>}
                <th className={`${TH} text-right`}>Daily target</th>
                <th className={TH}>Harvest</th>
                {pickCrops && <th className={TH}>Crops</th>}
                <th className={TH} />
              </tr>
            </thead>
            <tbody>
              {all.map((d) => {
                const orig = d.name ? base.get(d.name) : undefined;
                const dirty = !orig || !same(d, orig);
                const valid = d.operation_name.trim() !== "";
                return (
                  <tr key={d.key} data-testid={`op-${d.name ?? d.key}`} className={cn("border-b border-[var(--sd-line-soft)] last:border-0", !d.name && "bg-[var(--sd-bg-soft)]/60")}>
                    <td className="px-3 py-2">
                      <Input aria-label="Operation name" className="h-8 min-w-[11rem]" value={d.operation_name} onChange={(e) => patch(d.key, { operation_name: e.target.value })} />
                    </td>
                    <td className="px-3 py-2">
                      <FilterSelect aria-label="Activity type" className="h-8" value={d.activity_type} placeholder="Type" options={ACTIVITY_TYPES.map((c) => ({ value: c, label: c }))} onChange={(v) => patch(d.key, { activity_type: v })} />
                    </td>
                    <td className="px-3 py-2">
                      <input type="color" aria-label="Activity colour" className="h-8 w-10 cursor-pointer rounded border border-[var(--sd-line)] bg-transparent p-0.5" value={d.color || NO_COLOUR} onChange={(e) => patch(d.key, { color: e.target.value })} />
                    </td>
                    <td className="px-3 py-2">
                      <FilterSelect aria-label="Category" className="h-8" value={d.category} placeholder="Category" options={CATEGORIES.map((c) => ({ value: c, label: c }))} onChange={(v) => patch(d.key, { category: v })} />
                    </td>
                    <td className="px-3 py-2">
                      <Input aria-label="Work unit" className="h-8 w-28" value={d.work_uom} onChange={(e) => patch(d.key, { work_uom: e.target.value })} />
                    </td>
                    {canSeePay && (
                      <td className="px-3 py-2 text-right">
                        <div className="flex items-center justify-end gap-1.5">
                          <Input aria-label="Rate per unit" type="number" min="0" step="any" inputMode="decimal" placeholder="none" className="h-8 w-24 text-right tabular-nums" value={d.default_rate} onChange={(e) => patch(d.key, { default_rate: e.target.value })} />
                          <span className="w-10 truncate text-[11.5px] text-[var(--sd-quiet)]" title="Per unit of the work unit. A yardstick only: pay is made in HR / Work Management.">/{d.work_uom || "unit"}</span>
                        </div>
                      </td>
                    )}
                    <td className="px-3 py-2 text-right">
                      <div className="flex items-center justify-end gap-1.5">
                        <Input aria-label="Daily target" type="number" min="0" inputMode="decimal" placeholder="none" className="h-8 w-20 text-right tabular-nums" value={d.daily_target} onChange={(e) => patch(d.key, { daily_target: e.target.value })} />
                        <span className="w-10 truncate text-[11.5px] text-[var(--sd-quiet)]" title="Per person per day, in the work unit">{d.target_uom || d.work_uom || ""}/day</span>
                      </div>
                    </td>
                    <td className="px-3 py-2">
                      <Switch aria-label="Harvest operation" checked={d.is_harvest} onCheckedChange={(v) => patch(d.key, { is_harvest: v })} />
                    </td>
                    {pickCrops && (
                      <td className="px-3 py-2">
                        <CropsPicker name={d.operation_name} value={d.field_crops} choices={cropChoices} onChange={(v) => patch(d.key, { field_crops: v })} />
                      </td>
                    )}
                    <td className="px-3 py-2 text-right">
                      <Button size="sm" variant="outline" className="h-8 rounded-full px-3 text-[12px]" disabled={!dirty || !valid || busy === d.key} onClick={() => save(d)} aria-label={`Save ${d.operation_name || "new operation"}`}>
                        {busy === d.key ? "Saving…" : "Save"}
                      </Button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
