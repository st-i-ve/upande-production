import { Switch } from "@/components/ui/switch";
import { canStartCycle, groupUsesCycles } from "./model";
import { Choice, Hint, TextField, type StepProps } from "./parts";

/** Step 8 (optional): the blocks the crop goes on, and a first cycle on each when the crop runs cycles. */
export function WhereStep({ draft, data, set }: StepProps) {
  const target = draft.group_mode === "existing" ? draft.section : null;
  const groupName = draft.group_mode === "existing"
    ? data.sections.find((s) => s.name === draft.section)?.crop_name || draft.section
    : draft.new_group.crop_name || "the new crop group";
  const cycles = canStartCycle(draft, data);
  const named = draft.varieties.map((v) => v.variety_name.trim()).filter(Boolean);
  const byGroup = new Map<string, typeof data.units>();
  for (const u of data.units) {
    const k = u.crop || "No crop group";
    byGroup.set(k, [...(byGroup.get(k) ?? []), u]);
  }
  const toggle = (name: string, on: boolean) => set({ units: on ? [...draft.units, name] : draft.units.filter((u) => u !== name) });
  // a block running another group's cycle can take a planned first cycle (it waits), never be moved now
  const blocked = (running: string | null) => !!running && running !== target && !(cycles && draft.first_cycle && draft.cycle_status === "Planned");

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Choice
        label="Where it grows"
        value={draft.where}
        options={[
          { value: "later", label: "Later" },
          { value: "now", label: "Pick blocks now" },
        ]}
        onChange={(v) => set({ where: v })}
      />
      {draft.where === "later" ? (
        <Hint>Fine: add the crop to blocks later, from the Blocks or Crop Cycles page of {groupName}.</Hint>
      ) : data.units.length === 0 ? (
        <Hint>There are no blocks yet. Add them on the Blocks page, then start cycles there.</Hint>
      ) : (
        <>
          <div className="flex max-h-72 flex-col gap-3 overflow-y-auto rounded-[var(--sd-radius)] border border-[var(--sd-line)] p-3" data-testid="cs-units">
            {[...byGroup].map(([group, units]) => (
              <fieldset key={group} className="flex flex-col gap-1.5">
                <legend className="text-[11px] font-medium uppercase tracking-[0.1em] text-[var(--sd-quiet)]">{group}</legend>
                {units.map((u) => {
                  const no = blocked(u.running_group);
                  return (
                    <label key={u.name} className="flex items-center gap-2 text-[13px] text-[var(--sd-ink)]">
                      <input
                        type="checkbox"
                        className="h-4 w-4"
                        aria-label={u.name}
                        checked={draft.units.includes(u.name)}
                        disabled={no && !draft.units.includes(u.name)}
                        onChange={(e) => toggle(u.name, e.target.checked)}
                      />
                      <span>{u.name}</span>
                      <span className="text-[11.5px] text-[var(--sd-quiet)]">
                        {[u.unit_type, u.area_ha ? `${u.area_ha} ha` : null, no ? `grows ${u.running_group} now` : null].filter(Boolean).join(" · ")}
                      </span>
                    </label>
                  );
                })}
              </fieldset>
            ))}
          </div>
          {cycles ? (
            <div className="flex min-w-0 flex-col gap-3">
              <label htmlFor="cs-first-cycle" className="flex items-center gap-3 text-[13px] text-[var(--sd-ink)]">
                <Switch id="cs-first-cycle" aria-label="Start the first cycle on each block" checked={draft.first_cycle} onCheckedChange={(c) => set({ first_cycle: c })} />
                Start the first cycle on each block
              </label>
              {draft.first_cycle ? (
                <div className="grid gap-4 sm:grid-cols-3" data-testid="cs-first-cycle-form">
                  <TextField id="cs-cycle-start" type="date" label="Starts on" value={draft.cycle_start} onChange={(v) => set({ cycle_start: v })} />
                  <div className="flex min-w-0 flex-col gap-1.5">
                    <span className="text-[13px] font-medium text-[var(--sd-ink)]">Status</span>
                    <Choice
                      label="Cycle status"
                      value={draft.cycle_status}
                      options={[{ value: "Planned", label: "Planned" }, { value: "Active", label: "Active (planted)" }]}
                      onChange={(v) => set({ cycle_status: v })}
                    />
                  </div>
                  {named.length > 1 && (
                    <div className="flex min-w-0 flex-col gap-1.5">
                      <span className="text-[13px] font-medium text-[var(--sd-ink)]">Variety</span>
                      <Choice
                        label="Cycle variety"
                        value={draft.cycle_variety}
                        options={[{ value: "", label: "None yet" }, ...named.map((n) => ({ value: n, label: n }))]}
                        onChange={(v) => set({ cycle_variety: v })}
                      />
                    </div>
                  )}
                </div>
              ) : (
                <Hint>The blocks move into {groupName}; start cycles on them later.</Hint>
              )}
            </div>
          ) : (
            <Hint>
              {draft.ticks.uses_crop_cycles && !groupUsesCycles(draft, data)
                ? `${groupName} does not use crop cycles, so the blocks just move into it.`
                : `This crop does not use crop cycles: the blocks move into ${groupName}.`}
            </Hint>
          )}
        </>
      )}
    </div>
  );
}
