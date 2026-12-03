import { useState } from "react";
import { Pencil, Plus, Star, Trash2 } from "lucide-react";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { isError, type Envelope } from "@/lib/frappe";
import {
  CALCULATION_HINTS,
  deleteSamplingMethod,
  deleteSamplingType,
  saveSamplingMethod,
  saveSamplingType,
  type Calculation,
  type RecordsIn,
  type SampledItem,
  type SamplingCatalog,
  type SamplingMethod,
  type SamplingType,
} from "@/lib/sampling-api";
import { cn } from "@/lib/utils";

/** A row of pill buttons acting as a radio group: few options, all visible, one click. */
export function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
  disabled,
  render,
}: {
  label: string;
  value: T | null;
  options: readonly T[];
  onChange: (v: T) => void;
  disabled?: boolean;
  render?: (v: T) => string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1.5">
      {options.map((o) => (
        <button
          key={o}
          type="button"
          role="radio"
          aria-checked={value === o}
          disabled={disabled}
          onClick={() => onChange(o)}
          className={cn(
            "rounded-full border px-2.5 py-1 text-[12px] disabled:cursor-not-allowed",
            value === o ? "border-[var(--sd-ink)] bg-[var(--sd-ink)] text-[var(--sd-card)]" : "border-[var(--sd-line)] text-[var(--sd-muted)] hover:bg-[var(--sd-bg-soft)]",
          )}
        >
          {render ? render(o) : o}
        </button>
      ))}
    </div>
  );
}

const num = (v: string): number | null => (v.trim() === "" || !Number.isFinite(Number(v)) ? null : Math.max(0, Math.round(Number(v))));
const text = (v: number | string | null | undefined) => (v === null || v === undefined ? "" : String(v));

/**
 * The farm's sampling types and, under each, its methods: add, edit, delete, and pick the default method. Nothing is
 * fixed: the starting types (Dry matter, Fruit, Bed, Yield sampling) are records like any other.
 */
export function SamplingTypesEditor({ catalog, onChanged }: { catalog: SamplingCatalog; onChanged: () => void }) {
  const toast = useToast();
  const canEdit = catalog.can_edit;
  const [editingType, setEditingType] = useState<string | null>(null); // a type name, or "new"
  const [editingMethod, setEditingMethod] = useState<string | null>(null); // a method name, or "new:<type>"

  async function done<T>(r: Envelope<T>, msg: string) {
    if (isError(r)) {
      toast(r.error, "error");
      return false;
    }
    toast(msg);
    onChanged();
    return true;
  }

  async function removeType(t: SamplingType) {
    if (!window.confirm(`Delete ${t.sampling_type_name} and its methods?`)) return;
    await done(await deleteSamplingType(t.name), `${t.sampling_type_name} deleted.`);
  }

  async function removeMethod(m: SamplingMethod) {
    if (!window.confirm(`Delete the method ${m.method_name}?`)) return;
    await done(await deleteSamplingMethod(m.name), `${m.method_name} deleted.`);
  }

  return (
    <div className="flex min-w-0 flex-col gap-3" data-testid="sampling-types">
      {catalog.types.length === 0 && <p className="text-[13px] text-[var(--sd-muted)]">No sampling types yet.</p>}
      {catalog.types.map((t) =>
        editingType === t.name ? (
          <TypeForm
            key={t.name}
            catalog={catalog}
            type={t}
            onCancel={() => setEditingType(null)}
            onSave={async (data) => (await done(await saveSamplingType({ ...data, name: t.name }), `${t.sampling_type_name} saved.`)) && setEditingType(null)}
          />
        ) : (
          <section key={t.name} className="flex min-w-0 flex-col gap-2 rounded-[var(--sd-radius)] border border-[var(--sd-line-soft)] p-3" data-testid={`sampling-type-${t.name}`}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <h4 className="flex items-center gap-2 text-[13.5px] font-semibold text-[var(--sd-ink)]">
                  {t.sampling_type_name}
                  {!Number(t.enabled) && <span className="rounded-full bg-[var(--sd-bg-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--sd-quiet)]">Off</span>}
                </h4>
                <p className="text-[12px] text-[var(--sd-muted)]">
                  Samples a {t.sampled_item.toLowerCase()}
                  {t.measures ? ` · measures ${t.measures}` : ""} · recorded in {t.records_in}
                </p>
              </div>
              {canEdit && (
                <div className="flex flex-wrap gap-1.5">
                  <Button variant="outline" size="sm" aria-label={`Edit ${t.sampling_type_name}`} onClick={() => setEditingType(t.name)}>
                    <Pencil className="h-3.5 w-3.5" />
                  </Button>
                  <Button variant="outline" size="sm" aria-label={`Delete ${t.sampling_type_name}`} onClick={() => void removeType(t)}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              )}
            </div>
            <ul className="flex flex-col divide-y divide-[var(--sd-line-soft)]">
              {t.methods.map((m) =>
                editingMethod === m.name ? (
                  <li key={m.name} className="py-2">
                    <MethodForm
                      catalog={catalog}
                      typeName={t.name}
                      method={m}
                      onCancel={() => setEditingMethod(null)}
                      onSave={async (data) => (await done(await saveSamplingMethod({ ...data, name: m.name, sampling_type: t.name }), `${m.method_name} saved.`)) && setEditingMethod(null)}
                    />
                  </li>
                ) : (
                  <li key={m.name} className="flex flex-wrap items-center justify-between gap-2 py-2" data-testid={`sampling-method-${m.name}`}>
                    <div className="min-w-0">
                      <span className="text-[13px] font-medium text-[var(--sd-ink)]">{m.method_name}</span>
                      {t.default_method === m.name && <span className="ml-2 rounded-full bg-[var(--sd-alert-ok)] px-2 py-0.5 text-[11px] font-medium text-[var(--sd-sev-moderate)]">Default</span>}
                      {!Number(m.enabled) && <span className="ml-2 rounded-full bg-[var(--sd-bg-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--sd-quiet)]">Off</span>}
                      <p className="text-[12px] text-[var(--sd-muted)]">
                        {m.calculation}
                        {m.result_uom ? ` · ${m.result_uom}` : ""}
                        {m.instrument ? ` · ${m.instrument}` : ""}
                        {m.sample_size ? ` · ${m.sample_size} samples` : ""}
                        {m.frequency_days ? ` · every ${m.frequency_days} days` : ""}
                      </p>
                    </div>
                    {canEdit && (
                      <div className="flex flex-wrap gap-1.5">
                        {t.default_method !== m.name && (
                          <Button variant="outline" size="sm" aria-label={`Make ${m.method_name} the default of ${t.sampling_type_name}`} onClick={async () => void done(await saveSamplingMethod({ name: m.name, sampling_type: t.name, is_default: 1 }), `${m.method_name} is the default.`)}>
                            <Star className="h-3.5 w-3.5" />
                          </Button>
                        )}
                        <Button variant="outline" size="sm" aria-label={`Edit ${m.method_name}`} onClick={() => setEditingMethod(m.name)}>
                          <Pencil className="h-3.5 w-3.5" />
                        </Button>
                        <Button variant="outline" size="sm" aria-label={`Delete ${m.method_name}`} onClick={() => void removeMethod(m)}>
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    )}
                  </li>
                ),
              )}
            </ul>
            {t.methods.length === 0 && <p className="text-[12.5px] text-[var(--sd-muted)]">No methods yet.</p>}
            {canEdit &&
              (editingMethod === `new:${t.name}` ? (
                <MethodForm
                  catalog={catalog}
                  typeName={t.name}
                  onCancel={() => setEditingMethod(null)}
                  onSave={async (data) => (await done(await saveSamplingMethod({ ...data, sampling_type: t.name }), `${data.method_name} added.`)) && setEditingMethod(null)}
                />
              ) : (
                <div>
                  <Button variant="outline" size="sm" aria-label={`Add a method to ${t.sampling_type_name}`} onClick={() => setEditingMethod(`new:${t.name}`)}>
                    <Plus className="h-3.5 w-3.5" /> Add a method
                  </Button>
                </div>
              ))}
          </section>
        ),
      )}
      {canEdit &&
        (editingType === "new" ? (
          <TypeForm
            catalog={catalog}
            onCancel={() => setEditingType(null)}
            onSave={async (data) => (await done(await saveSamplingType(data), `${data.sampling_type_name} added.`)) && setEditingType(null)}
          />
        ) : (
          <div>
            <Button variant="outline" size="sm" onClick={() => setEditingType("new")}>
              <Plus className="h-3.5 w-3.5" /> Add a sampling type
            </Button>
          </div>
        ))}
    </div>
  );
}

interface TypeDraft {
  sampling_type_name: string;
  sampled_item: SampledItem;
  measures: string;
  records_in: RecordsIn;
  enabled: 0 | 1;
}

function TypeForm({ catalog, type, onSave, onCancel }: { catalog: SamplingCatalog; type?: SamplingType; onSave: (d: TypeDraft) => Promise<unknown>; onCancel: () => void }) {
  const [d, setD] = useState<TypeDraft>({
    sampling_type_name: type?.sampling_type_name ?? "",
    sampled_item: type?.sampled_item ?? "Unit",
    measures: type?.measures ?? "",
    records_in: type?.records_in ?? "Sampling Record",
    enabled: type ? (Number(type.enabled) ? 1 : 0) : 1,
  });
  const [busy, setBusy] = useState(false);
  const id = `st-${type?.name ?? "new"}`;
  return (
    <div className="flex min-w-0 flex-col gap-3 rounded-[var(--sd-radius)] bg-[var(--sd-bg-soft)] p-3" data-testid="sampling-type-form">
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-name`}>Sampling type</Label>
          <Input id={`${id}-name`} value={d.sampling_type_name} disabled={!!type} onChange={(e) => setD({ ...d, sampling_type_name: e.target.value })} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-measures`}>What it measures</Label>
          <Input id={`${id}-measures`} value={d.measures} placeholder="e.g. Dry matter %, Fruit count" onChange={(e) => setD({ ...d, measures: e.target.value })} />
        </div>
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-[12.5px] font-medium text-[var(--sd-ink)]">What is sampled</span>
        <Choice label="What is sampled" value={d.sampled_item} options={catalog.sampled_items} onChange={(v) => setD({ ...d, sampled_item: v })} />
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-[12.5px] font-medium text-[var(--sd-ink)]">Recorded in</span>
        <Choice label="Recorded in" value={d.records_in} options={catalog.records_in} onChange={(v) => setD({ ...d, records_in: v })} />
      </div>
      <label className="flex items-center gap-2 text-[13px] text-[var(--sd-ink)]">
        <Switch aria-label="Enabled" checked={!!d.enabled} onCheckedChange={(c) => setD({ ...d, enabled: c ? 1 : 0 })} /> Enabled
      </label>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="outline" size="sm" onClick={onCancel} disabled={busy}>Cancel</Button>
        <Button
          type="button"
          size="sm"
          disabled={busy || !d.sampling_type_name.trim()}
          onClick={async () => {
            setBusy(true);
            await onSave(d);
            setBusy(false);
          }}
        >
          {busy ? "Saving…" : "Save type"}
        </Button>
      </div>
    </div>
  );
}

interface MethodDraft {
  method_name: string;
  calculation: Calculation;
  result_uom: string;
  instrument: string;
  sample_size: string;
  frequency_days: string;
  enabled: 0 | 1;
}

function MethodForm({
  catalog,
  typeName,
  method,
  onSave,
  onCancel,
}: {
  catalog: SamplingCatalog;
  typeName: string;
  method?: SamplingMethod;
  onSave: (d: { method_name: string; calculation: Calculation; result_uom: string | null; instrument: string | null; sample_size: number | null; frequency_days: number | null; enabled: 0 | 1 }) => Promise<unknown>;
  onCancel: () => void;
}) {
  const [d, setD] = useState<MethodDraft>({
    method_name: method?.method_name ?? "",
    calculation: method?.calculation ?? "Direct value",
    result_uom: method?.result_uom ?? "",
    instrument: method?.instrument ?? "",
    sample_size: text(method?.sample_size),
    frequency_days: text(method?.frequency_days),
    enabled: method ? (Number(method.enabled) ? 1 : 0) : 1,
  });
  const [busy, setBusy] = useState(false);
  const id = `sm-${method?.name ?? `new-${typeName}`}`;
  return (
    <div className="flex min-w-0 flex-col gap-3 rounded-[var(--sd-radius)] bg-[var(--sd-bg-soft)] p-3" data-testid="sampling-method-form">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={`${id}-name`}>Method</Label>
        <Input id={`${id}-name`} value={d.method_name} placeholder="e.g. Oven drying, Direct reading" onChange={(e) => setD({ ...d, method_name: e.target.value })} />
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-[12.5px] font-medium text-[var(--sd-ink)]">How the value is obtained</span>
        <Choice label="How the value is obtained" value={d.calculation} options={catalog.calculations} onChange={(v) => setD({ ...d, calculation: v })} />
        <p className="text-[11.5px] text-[var(--sd-quiet)]">{CALCULATION_HINTS[d.calculation]}</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-uom`}>Result unit</Label>
          <Input id={`${id}-uom`} value={d.result_uom} placeholder={d.calculation === "Wet and dry weights" ? "%" : "e.g. %, fruit, cm"} onChange={(e) => setD({ ...d, result_uom: e.target.value })} />
        </div>
        {d.calculation === "Direct value" && (
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={`${id}-instrument`}>Instrument (optional)</Label>
            <Input id={`${id}-instrument`} value={d.instrument} placeholder="e.g. the dry matter meter" onChange={(e) => setD({ ...d, instrument: e.target.value })} />
          </div>
        )}
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-size`}>Sample size</Label>
          <Input id={`${id}-size`} inputMode="numeric" value={d.sample_size} onChange={(e) => setD({ ...d, sample_size: e.target.value })} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-freq`}>Every (days)</Label>
          <Input id={`${id}-freq`} inputMode="numeric" value={d.frequency_days} onChange={(e) => setD({ ...d, frequency_days: e.target.value })} />
        </div>
      </div>
      <label className="flex items-center gap-2 text-[13px] text-[var(--sd-ink)]">
        <Switch aria-label="Method enabled" checked={!!d.enabled} onCheckedChange={(c) => setD({ ...d, enabled: c ? 1 : 0 })} /> Enabled
      </label>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="outline" size="sm" onClick={onCancel} disabled={busy}>Cancel</Button>
        <Button
          type="button"
          size="sm"
          disabled={busy || !d.method_name.trim()}
          onClick={async () => {
            setBusy(true);
            await onSave({
              method_name: d.method_name.trim(),
              calculation: d.calculation,
              result_uom: d.result_uom.trim() || null,
              instrument: d.calculation === "Direct value" ? d.instrument.trim() || null : null,
              sample_size: num(d.sample_size),
              frequency_days: num(d.frequency_days),
              enabled: d.enabled,
            });
            setBusy(false);
          }}
        >
          {busy ? "Saving…" : "Save method"}
        </Button>
      </div>
    </div>
  );
}
