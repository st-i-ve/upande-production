import { Switch } from "@/components/ui/switch";
import type { PropertyKey } from "@/lib/properties";
import { DRY_MATTER_PROPS, HARVEST_PROPS, OWN_STEP_PROPS, PROPERTY_EXPLAIN, STEP_TITLES, settingsOf } from "./model";
import { Choice, Hint, PropertySettings, type StepProps } from "./parts";

/** Step 3: the property checklist, each tick with what it switches on. Settings of ticks without a step of their
 *  own (harvest, forecast, dry matter) open under the tick. */
export function PropertiesStep({ draft, data, set }: StepProps) {
  const tick = (key: string, on: boolean) => set({ ticks: { ...draft.ticks, [key]: on ? 1 : 0 } });
  return (
    <ul className="flex flex-col divide-y divide-[var(--sd-line-soft)]">
      {data.properties.map((p) => {
        const on = !!draft.ticks[p.key];
        const id = `cs-prop-${p.key}`;
        const inline = on && !OWN_STEP_PROPS.has(p.key) ? settingsOf(data.properties, [p.key]) : [];
        const later = on && OWN_STEP_PROPS.has(p.key) && settingsOf(data.properties, [p.key]).length > 0;
        return (
          <li key={p.key} className="flex flex-col gap-3 py-3" data-testid={`cs-property-${p.key}`}>
            <label htmlFor={id} className="flex items-start justify-between gap-3">
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-[13px] font-medium text-[var(--sd-ink)]">{p.label}</span>
                <span className="text-[12px] text-[var(--sd-muted)]">{PROPERTY_EXPLAIN[p.key as PropertyKey] ?? ""}</span>
              </span>
              <Switch id={id} aria-label={p.label} checked={on} onCheckedChange={(c) => tick(p.key, c)} />
            </label>
            {inline.length > 0 && <PropertySettings properties={inline} draft={draft} set={set} uom={draft.harvest_uom} />}
            {later && (
              <p className="text-[11.5px] text-[var(--sd-quiet)]">
                Its settings come on the {HARVEST_PROPS.includes(p.key as PropertyKey) ? STEP_TITLES.harvest : DRY_MATTER_PROPS.includes(p.key as PropertyKey) ? STEP_TITLES.drymatter : STEP_TITLES.forecast} step.
              </p>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** Step 4: weighed or in containers, then grades and count sizes when ticked. */
export function HarvestStep({ draft, data, set }: StepProps) {
  const containers = !!draft.ticks.harvested_in_containers;
  const uom = draft.harvest_uom || "units";
  const shown = settingsOf(data.properties, HARVEST_PROPS.filter((k) => draft.ticks[k]));
  const off = HARVEST_PROPS.filter((k) => k !== "harvested_in_containers" && !draft.ticks[k] && data.properties.some((p) => p.key === k));
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div className="flex flex-col gap-1.5">
        <span className="text-[13px] font-medium text-[var(--sd-ink)]">How a harvest is counted</span>
        <Choice
          label="How a harvest is counted"
          value={containers ? "containers" : "weighed"}
          options={[
            { value: "weighed", label: `Weighed or counted in ${uom}` },
            { value: "containers", label: "In containers (crates, buckets, bunches ...)" },
          ]}
          onChange={(v) => set({ ticks: { ...draft.ticks, harvested_in_containers: v === "containers" ? 1 : 0 } })}
        />
        <Hint>
          {containers
            ? `Pickers count containers; each holds the content below, in ${uom}.`
            : `Each harvest is recorded as a quantity in ${uom}.`}
        </Hint>
      </div>
      <PropertySettings properties={shown} draft={draft} set={set} uom={draft.harvest_uom} />
      {off.length > 0 && (
        <Hint>
          {off.map((k) => data.properties.find((p) => p.key === k)?.label).join(" and ")} {off.length > 1 ? "are" : "is"} off. Tick {off.length > 1 ? "them" : "it"} on What it does if this crop needs {off.length > 1 ? "them" : "it"}.
        </Hint>
      )}
    </div>
  );
}

/** Step 6 (only when dry matter testing is ticked): how maturity is followed and the targets. */
export function DryMatterStep({ draft, data, set }: StepProps) {
  return <PropertySettings properties={settingsOf(data.properties, DRY_MATTER_PROPS)} draft={draft} set={set} uom={draft.harvest_uom} />;
}
