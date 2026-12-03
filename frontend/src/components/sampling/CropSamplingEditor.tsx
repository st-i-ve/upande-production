import { useCallback, useEffect, useState } from "react";
import { Lock } from "lucide-react";
import { RowsSkeleton } from "@/components/Loading";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { isError } from "@/lib/frappe";
import { getCropSampling, rowMethod, saveCropSampling, type CropSampling, type CropSamplingRow, type SamplingCatalog } from "@/lib/sampling-api";
import { Choice } from "./SamplingTypesEditor";

const CROP = "__crop__";

const toNum = (v: string): number | null => (v.trim() === "" || !Number.isFinite(Number(v)) ? null : Math.max(0, Math.round(Number(v))));

/** The rows to save for a set of switched-on types, in catalog order. Exported for tests. */
export function rowsToSave(catalog: SamplingCatalog, rows: Record<string, CropSamplingRow>): CropSamplingRow[] {
  return catalog.types.filter((t) => rows[t.name]).map((t) => {
    const r = rows[t.name];
    return { sampling_type: t.name, default_method: r.default_method || null, sample_size: r.sample_size ?? null, frequency_days: r.frequency_days ?? null };
  });
}

/**
 * Which sampling types one crop (or one of its sub-crops) uses, and for each the default method, sample size and
 * frequency. A sub-crop's rows replace the crop's row of the same type; a type switched off on a sub-crop follows the crop.
 */
export function CropSamplingEditor({ fieldCrop, catalog, onSaved }: { fieldCrop: string; catalog: SamplingCatalog; onSaved?: () => void }) {
  const toast = useToast();
  const [data, setData] = useState<CropSampling | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [target, setTarget] = useState(CROP);
  const [rows, setRows] = useState<Record<string, CropSamplingRow>>({});
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setFailure(null);
    const r = await getCropSampling(fieldCrop);
    if (isError(r)) {
      setFailure(r.error);
      return;
    }
    setData(r);
  }, [fieldCrop]);

  useEffect(() => {
    setData(null);
    setTarget(CROP);
    void load();
  }, [load]);

  const sub = data?.sub_crops.find((s) => s.name === target) ?? null;
  useEffect(() => {
    if (!data) return;
    const source = target === CROP ? data.rows : (data.sub_crops.find((s) => s.name === target)?.rows ?? []);
    setRows(Object.fromEntries(source.map((r) => [r.sampling_type, { ...r }])));
  }, [data, target]);

  if (failure) return <p role="alert" className="text-[13px] text-[var(--sd-sev-high)]">{failure}</p>;
  if (!data) return <RowsSkeleton rows={3} />;
  const canEdit = !!data.can_edit && catalog.can_edit;
  const types = catalog.types.filter((t) => !!Number(t.enabled) || rows[t.name]);
  const inherited = new Set(target === CROP ? [] : data.rows.map((r) => r.sampling_type));

  async function save() {
    if (!data) return;
    setBusy(true);
    const r = await saveCropSampling(data.field_crop, rowsToSave(catalog, rows), target === CROP ? null : target);
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    toast(`${sub ? sub.sub_crop_name : data.crop_name}: sampling saved.`);
    await load();
    onSaved?.();
  }

  const set = (type: string, patch: Partial<CropSamplingRow>) => setRows((cur) => ({ ...cur, [type]: { ...cur[type], ...patch } }));

  return (
    <div className="flex min-w-0 flex-col gap-3" data-testid={`crop-sampling-${data.field_crop}`}>
      {!canEdit && (
        <div role="note" className="flex items-center gap-2 rounded-[var(--sd-radius-toast)] bg-[var(--sd-alert-info)] px-3 py-2 text-[12.5px] text-[var(--sd-ink)]">
          <Lock className="h-3.5 w-3.5 shrink-0 text-[var(--sd-quiet)]" />
          You can read this crop's sampling but not change it.
        </div>
      )}
      {data.sub_crops.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <span className="text-[12px] font-medium uppercase tracking-[0.1em] text-[var(--sd-quiet)]">For</span>
          <Choice
            label="Sampling for"
            value={target}
            options={[CROP, ...data.sub_crops.map((s) => s.name)]}
            render={(v) => (v === CROP ? data.crop_name : (data.sub_crops.find((s) => s.name === v)?.sub_crop_name ?? v))}
            onChange={setTarget}
          />
          {sub && <p className="text-[11.5px] text-[var(--sd-quiet)]">A type switched on here replaces {data.crop_name}'s; switched off, {sub.sub_crop_name} samples as {data.crop_name}.</p>}
        </div>
      )}
      {types.length === 0 ? (
        <p className="text-[13px] text-[var(--sd-muted)]">No sampling types yet. Add one above.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-[var(--sd-line-soft)]">
          {types.map((t) => {
            const row = rows[t.name];
            const on = !!row;
            const methods = t.methods.filter((m) => !!Number(m.enabled));
            const chosen = row ? rowMethod(row, t) : null;
            const m = methods.find((x) => x.name === chosen);
            const id = `samp-${data.field_crop}-${t.name}`;
            return (
              <li key={t.name} className="flex flex-col gap-2.5 py-3" data-testid={`crop-sampling-type-${t.name}`}>
                <label htmlFor={id} className="flex items-center justify-between gap-3">
                  <span className="min-w-0">
                    <span className="text-[13px] font-medium text-[var(--sd-ink)]">{t.sampling_type_name}</span>
                    <span className="block text-[11.5px] text-[var(--sd-quiet)]">
                      {t.sampled_item}
                      {t.measures ? ` · ${t.measures}` : ""}
                      {!on && inherited.has(t.name) ? ` · as ${data.crop_name}` : ""}
                    </span>
                  </span>
                  <Switch
                    id={id}
                    aria-label={`Sample ${t.sampling_type_name}`}
                    checked={on}
                    disabled={!canEdit}
                    onCheckedChange={(c) =>
                      setRows((cur) => {
                        const next = { ...cur };
                        if (c) next[t.name] = { sampling_type: t.name, default_method: null, sample_size: null, frequency_days: null };
                        else delete next[t.name];
                        return next;
                      })
                    }
                  />
                </label>
                {on && (
                  <div className="flex flex-col gap-2.5 rounded-[var(--sd-radius)] bg-[var(--sd-bg-soft)] p-3">
                    {methods.length === 0 ? (
                      <p className="text-[12.5px] text-[var(--sd-muted)]">{t.sampling_type_name} has no method yet.</p>
                    ) : (
                      <div className="flex flex-col gap-1.5">
                        <span className="text-[12.5px] font-medium text-[var(--sd-ink)]">Default method</span>
                        <Choice
                          label={`${t.sampling_type_name} method`}
                          value={chosen}
                          options={methods.map((x) => x.name)}
                          render={(v) => methods.find((x) => x.name === v)?.method_name ?? v}
                          disabled={!canEdit}
                          onChange={(v) => set(t.name, { default_method: v })}
                        />
                        {m && (
                          <p className="text-[11.5px] text-[var(--sd-quiet)]">
                            {m.calculation}
                            {m.result_uom ? ` · ${m.result_uom}` : ""}
                            {m.instrument ? ` · ${m.instrument}` : ""}
                          </p>
                        )}
                      </div>
                    )}
                    <div className="grid gap-3 sm:grid-cols-2">
                      <label className="flex flex-col gap-1.5 text-[12.5px] font-medium text-[var(--sd-ink)]">
                        Sample size
                        <Input
                          aria-label={`${t.sampling_type_name} sample size`}
                          inputMode="numeric"
                          disabled={!canEdit}
                          placeholder={m?.sample_size ? String(m.sample_size) : "as the method"}
                          value={row.sample_size ?? ""}
                          onChange={(e) => set(t.name, { sample_size: toNum(e.target.value) })}
                        />
                      </label>
                      <label className="flex flex-col gap-1.5 text-[12.5px] font-medium text-[var(--sd-ink)]">
                        Every (days)
                        <Input
                          aria-label={`${t.sampling_type_name} every days`}
                          inputMode="numeric"
                          disabled={!canEdit}
                          placeholder={m?.frequency_days ? String(m.frequency_days) : "as the method"}
                          value={row.frequency_days ?? ""}
                          onChange={(e) => set(t.name, { frequency_days: toNum(e.target.value) })}
                        />
                      </label>
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {canEdit && (
        <div className="flex justify-end">
          <Button size="sm" onClick={() => void save()} disabled={busy}>
            {busy ? "Saving…" : `Save sampling for ${sub ? sub.sub_crop_name : data.crop_name}`}
          </Button>
        </div>
      )}
    </div>
  );
}
