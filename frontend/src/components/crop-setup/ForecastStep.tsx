import { useEffect } from "react";
import { TableEditor } from "@/components/onboarding/CropPropertiesEditor";
import { Switch } from "@/components/ui/switch";
import type { SettingTable } from "@/lib/crop-properties-api";
import type { HarvestPattern } from "@/lib/crop-setup-api";
import type { ForecastMethod } from "@/lib/forecast-api";
import { cn } from "@/lib/utils";
import { FORECAST_PROPS, METHOD_EXPLAIN, METHOD_FIELDS, METHODS, fieldLabel, settingsOf, suggestedMethod, type Draft } from "./model";
import { Choice, Hint, PropertySettings, TextField, type StepProps } from "./parts";

const PATTERN_LABELS: Record<HarvestPattern, string> = {
  Once: "Once (one or two weeks)",
  Continuous: "Continuously over the season",
  Interval: "Every few weeks",
};

function yieldByAge(uom: string): SettingTable {
  return {
    fieldname: "yield_by_age",
    label: "Yield by tree age",
    columns: [
      { fieldname: "age_years", label: "Tree age (years)", fieldtype: "Float" },
      { fieldname: "kg_per_plant", label: `Yield per tree (${uom || "units"})`, fieldtype: "Float" },
    ],
    rows: [],
  };
}

/** Step 5: the forecast method and only the figures it works from; Per cut also asks the flush settings. */
export function ForecastStep({ draft, data, set }: StepProps) {
  const fc = draft.forecast;
  const setFc = (patch: Partial<Draft["forecast"]>) => set({ forecast: { ...fc, ...patch } });
  const method = fc.method;
  const uom = draft.harvest_uom;

  // a method is picked for the user from the ticks; they can change it
  useEffect(() => {
    if (!fc.method) set({ forecast: { ...fc, method: suggestedMethod(draft) } });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const treeOff = !draft.ticks.tree_yield_model;
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <div role="radiogroup" aria-label="Forecast method" className="grid gap-2 sm:grid-cols-2">
        {(data.methods?.length ? data.methods : METHODS).map((m: ForecastMethod) => {
          const disabled = m === "Tree model" && treeOff;
          return (
            <button
              key={m}
              type="button"
              role="radio"
              aria-checked={method === m}
              aria-label={m}
              disabled={disabled}
              title={disabled ? "Tick Tree yield model on What it does first." : undefined}
              onClick={() => setFc({ method: m })}
              className={cn(
                "flex min-w-0 flex-col items-start gap-1 rounded-[var(--sd-radius)] border p-3 text-left disabled:cursor-not-allowed disabled:opacity-40",
                method === m ? "border-[var(--sd-ink)] bg-[var(--sd-bg-soft)]" : "border-[var(--sd-line)] hover:bg-[var(--sd-bg-soft)]",
              )}
            >
              <span className="text-[13.5px] font-semibold text-[var(--sd-ink)]">{m}</span>
              <span className="text-[12px] text-[var(--sd-muted)]">{METHOD_EXPLAIN[m]}</span>
            </button>
          );
        })}
      </div>

      {method && method !== "Manual" && (
        <div className="flex min-w-0 flex-col gap-4" data-testid="cs-forecast-figures">
          {METHOD_FIELDS[method].length > 0 && (
            <div className="grid gap-4 sm:grid-cols-3">
              {METHOD_FIELDS[method].map((f) => (
                <TextField
                  key={f}
                  id={`cs-fc-${f}`}
                  label={fieldLabel(f, uom)}
                  numeric
                  value={fc.figures[f] ?? ""}
                  onChange={(v) => setFc({ figures: { ...fc.figures, [f]: v } })}
                  hint={f === "plants_per_ha" ? "Optional: a cycle's own plant count is used first." : undefined}
                />
              ))}
            </div>
          )}
          {method === "Tree model" && (
            <TableEditor table={yieldByAge(uom)} rows={fc.yield_by_age} onChange={(rows) => setFc({ yield_by_age: rows })} />
          )}
          <div className="flex min-w-0 flex-col gap-1.5">
            <span className="text-[13px] font-medium text-[var(--sd-ink)]">The harvest comes</span>
            <Choice
              label="The harvest comes"
              value={fc.harvest_pattern}
              options={(Object.keys(PATTERN_LABELS) as HarvestPattern[]).map((p) => ({ value: p, label: PATTERN_LABELS[p] }))}
              onChange={(v) => setFc({ harvest_pattern: v })}
            />
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <TextField id="cs-fc-weeks-first" label="Weeks from planting to first harvest" numeric value={fc.weeks_to_first_harvest} onChange={(v) => setFc({ weeks_to_first_harvest: v })} />
            {fc.harvest_pattern !== "Continuous" && (
              <TextField id="cs-fc-window" label="Harvest lasts (weeks)" numeric value={fc.harvest_window_weeks} onChange={(v) => setFc({ harvest_window_weeks: v })} />
            )}
            {fc.harvest_pattern === "Interval" && (
              <TextField id="cs-fc-interval" label="Weeks between picks" numeric value={fc.harvest_interval_weeks} onChange={(v) => setFc({ harvest_interval_weeks: v })} />
            )}
          </div>
        </div>
      )}
      {method === "Manual" && <Hint>Nothing to fill in: the forecast is typed in on the Forecast page.</Hint>}

      <PropertySettings properties={settingsOf(data.properties, FORECAST_PROPS.filter((k) => draft.ticks[k]))} draft={draft} set={set} uom={uom} />

      <div className="grid gap-4 sm:grid-cols-2">
        <TextField id="cs-fc-losses" label="Losses (%)" numeric value={fc.losses_pct} onChange={(v) => setFc({ losses_pct: v })} hint="Taken off every forecast: field losses, rejects." />
        <label htmlFor="cs-fc-samples" className="flex items-start gap-3 pt-6 text-[12.5px] text-[var(--sd-muted)]">
          <Switch id="cs-fc-samples" aria-label="Yield samples correct the forecast" checked={fc.samples_correct} onCheckedChange={(c) => setFc({ samples_correct: c })} />
          <span>Yield samples correct the forecast: a cycle's newest sample replaces the expected yield.</span>
        </label>
      </div>
    </div>
  );
}
