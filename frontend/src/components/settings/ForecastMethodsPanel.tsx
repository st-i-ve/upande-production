import { Fragment, useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { RowsSkeleton } from "@/components/Loading";
import { useToast } from "@/components/Toast";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  FORECAST_METHODS,
  forecastMatrix,
  saveCropForecast,
  saveVarietyForecast,
  type CropForecastRow,
  type ForecastMatrix,
  type ForecastMethod,
  type MethodAvailability,
} from "@/lib/forecast-api";
import { isError } from "@/lib/frappe";
import { cn } from "@/lib/utils";

/** "18 Kg per crate", "Weighed", "—". */
export function containerText(c: Pick<CropForecastRow, "container" | "weighed" | "content_per_container" | "unit">): string {
  if (c.weighed) return "Weighed";
  if (!c.container) return "—";
  const content = c.content_per_container ? `${c.content_per_container} ${c.unit ?? ""} per ` : "";
  return `${content}${c.container.toLowerCase()}`.trim();
}

function MethodRadio({
  name,
  avail,
  checked,
  disabled,
  label,
  onPick,
}: {
  name: string;
  avail: MethodAvailability;
  checked: boolean;
  disabled: boolean;
  label: string;
  onPick: () => void;
}) {
  const missing = avail.missing;
  return (
    <td className="px-2 py-2 text-center">
      <span title={missing ?? undefined} className="inline-flex">
        <input
          type="radio"
          name={name}
          aria-label={label}
          aria-description={missing ?? undefined}
          checked={checked}
          disabled={disabled || !!missing}
          onChange={onPick}
          className={cn("h-4 w-4 accent-[var(--sd-ink)]", missing && "cursor-not-allowed opacity-40")}
        />
      </span>
    </td>
  );
}

/**
 * Settings, Forecast: the method matrix. One row per crop, grouped by section, expandable to its varieties for an
 * override. One method per row; a method missing its inputs is disabled with a tooltip saying what is missing. Then
 * the crop's unit, container, losses % and whether yield samples correct the forecast. Managers edit; others read.
 */
export function ForecastMethodsPanel() {
  const toast = useToast();
  const [data, setData] = useState<ForecastMatrix | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const r = await forecastMatrix();
    if (isError(r)) {
      setFailure(r.error);
      return;
    }
    setFailure(null);
    setData(r);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (failure) return <p role="alert" className="text-[13px] text-[var(--sd-sev-high)]">{failure}</p>;
  if (!data) return <RowsSkeleton rows={5} />;

  const canEdit = !!data.can_edit;

  async function saveCrop(crop: string, patch: Parameters<typeof saveCropForecast>[1]) {
    setBusy(true);
    const r = await saveCropForecast(crop, patch);
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    await load();
  }

  async function saveVariety(variety: string, method: ForecastMethod | null) {
    setBusy(true);
    const r = await saveVarietyForecast(variety, method);
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    await load();
  }

  const toggle = (k: string) =>
    setOpen((cur) => {
      const next = new Set(cur);
      if (next.has(k)) next.delete(k);
      else next.add(k);
      return next;
    });

  const crops = data.sections.flatMap((s) => s.crops);
  if (!crops.length) return <p className="py-6 text-center text-[13px] text-[var(--sd-muted)]">No crops yet.</p>;

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[900px] text-[13px]" aria-label="Forecast methods">
        <thead>
          <tr className="border-b border-[var(--sd-line)] text-left text-[11.5px] uppercase tracking-wide text-[var(--sd-quiet)]">
            <th className="px-2 py-2 font-medium">Crop</th>
            {FORECAST_METHODS.map((m) => (
              <th key={m} className="px-2 py-2 text-center font-medium">{m}</th>
            ))}
            <th className="px-2 py-2 font-medium">Unit</th>
            <th className="px-2 py-2 font-medium">Container</th>
            <th className="px-2 py-2 font-medium">Losses %</th>
            <th className="px-2 py-2 font-medium">Samples correct it</th>
          </tr>
        </thead>
        <tbody>
          {data.sections.map((s) => (
            <Fragment key={s.name ?? "_none"}>
              <tr>
                <th colSpan={10} scope="colgroup" className="bg-[var(--sd-bg-soft)] px-2 py-1.5 text-left text-[12px] font-semibold text-[var(--sd-ink)]">
                  {s.name ?? "Not in a section"}
                </th>
              </tr>
              {s.crops.map((c) => {
                const avail = Object.fromEntries(c.methods.map((m) => [m.method, m]));
                const expanded = open.has(c.name);
                return (
                  <Fragment key={c.name}>
                    <tr className="border-b border-[var(--sd-line)]" data-testid={`forecast-row-${c.name}`}>
                      <td className="px-2 py-2">
                        <button
                          type="button"
                          className="inline-flex items-center gap-1 font-medium text-[var(--sd-ink)] disabled:cursor-default"
                          aria-expanded={expanded}
                          aria-label={`${expanded ? "Hide" : "Show"} the varieties of ${c.crop_name}`}
                          disabled={!c.varieties.length}
                          onClick={() => toggle(c.name)}
                        >
                          {c.varieties.length ? (expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />) : <span className="w-3.5" />}
                          {c.crop_name}
                        </button>
                        {!c.method && <span className="ml-1.5 text-[11px] text-[var(--sd-quiet)]">(from its data)</span>}
                      </td>
                      {FORECAST_METHODS.map((m) => (
                        <MethodRadio
                          key={m}
                          name={`method-${c.name}`}
                          avail={avail[m] ?? { method: m, missing: null }}
                          checked={c.effective_method === m}
                          disabled={!canEdit || busy}
                          label={`${c.crop_name}: ${m}`}
                          onPick={() => void saveCrop(c.name, { method: m })}
                        />
                      ))}
                      <td className="px-2 py-2 text-[var(--sd-muted)]">{c.unit ?? "—"}</td>
                      <td className="px-2 py-2 text-[var(--sd-muted)]">{containerText(c)}</td>
                      <td className="px-2 py-2">
                        <Input
                          key={`${c.name}:${c.losses_pct}`}
                          aria-label={`${c.crop_name}: losses %`}
                          defaultValue={c.losses_pct ? String(c.losses_pct) : ""}
                          inputMode="decimal"
                          className="h-8 w-20 tabular-nums"
                          disabled={!canEdit || busy}
                          onBlur={(e) => {
                            const v = Number(e.target.value || 0);
                            if (Number.isFinite(v) && v !== c.losses_pct) void saveCrop(c.name, { losses_pct: v });
                          }}
                        />
                      </td>
                      <td className="px-2 py-2">
                        <Switch
                          aria-label={`${c.crop_name}: samples correct it`}
                          checked={!!c.samples_correct}
                          disabled={!canEdit || busy}
                          onCheckedChange={(on) => void saveCrop(c.name, { samples_correct: on ? 1 : 0 })}
                        />
                      </td>
                    </tr>
                    {expanded &&
                      c.varieties.map((v) => {
                        const va = Object.fromEntries(v.methods.map((m) => [m.method, m]));
                        return (
                          <tr key={v.name} className="border-b border-[var(--sd-line)] bg-[var(--sd-bg-soft)]/40" data-testid={`forecast-variety-${v.name}`}>
                            <td className="px-2 py-1.5 pl-8 text-[var(--sd-muted)]">
                              {v.variety_name}
                              <label className="ml-3 inline-flex items-center gap-1 text-[11.5px]">
                                <input
                                  type="radio"
                                  name={`variety-${v.name}`}
                                  aria-label={`${v.variety_name}: as the crop`}
                                  checked={!v.method}
                                  disabled={!canEdit || busy}
                                  onChange={() => void saveVariety(v.name, null)}
                                  className="h-3.5 w-3.5 accent-[var(--sd-ink)]"
                                />
                                As crop
                              </label>
                            </td>
                            {FORECAST_METHODS.map((m) => (
                              <MethodRadio
                                key={m}
                                name={`variety-${v.name}`}
                                avail={va[m] ?? { method: m, missing: null }}
                                checked={v.method === m}
                                disabled={!canEdit || busy}
                                label={`${v.variety_name}: ${m}`}
                                onPick={() => void saveVariety(v.name, m)}
                              />
                            ))}
                            <td colSpan={4} />
                          </tr>
                        );
                      })}
                  </Fragment>
                );
              })}
            </Fragment>
          ))}
        </tbody>
      </table>
      {!canEdit && <p className="mt-3 text-[12px] text-[var(--sd-quiet)]">Only a Production Manager can change the forecast methods.</p>}
    </div>
  );
}
