import { ItemField } from "@/components/cycles/ItemField";
import { HARVEST_UNITS } from "@/components/settings/FieldCropsPanel";
import { LAYOUT_LABELS } from "@/components/onboarding/shared";
import { Label } from "@/components/ui/label";
import { Picker } from "@/components/ui/picker";
import type { Layout } from "@/lib/onboarding-api";
import { cn } from "@/lib/utils";
import { Choice, Hint, TextField, type StepProps } from "./parts";

const NEW = "__new__";

/** Step 1: the crop's name, category (picked or new), harvest unit, product item and colour. */
export function CropStep({ draft, data, set }: StepProps) {
  const categories = data.crop_categories.map((c) => ({ value: c.name, label: c.parent ? `${c.name} (${c.parent})` : c.name }));
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField id="cs-crop-name" label="Crop name" value={draft.crop_name} onChange={(v) => set({ crop_name: v })} placeholder="e.g. Basil" />
        <TextField
          id="cs-harvest-uom"
          label="Harvested in"
          list="cs-harvest-units"
          value={draft.harvest_uom}
          onChange={(v) => set({ harvest_uom: v })}
          hint="The unit harvests and forecasts are counted in. Pick one or type any unit of measure."
        />
      </div>
      <datalist id="cs-harvest-units">
        {HARVEST_UNITS.map((u) => <option key={u} value={u} />)}
      </datalist>

      <div className="flex min-w-0 flex-col gap-2">
        <span className="text-[13px] font-medium text-[var(--sd-ink)]">Crop category</span>
        <Hint>What kind of crop this is (vegetables, fruit, flowers ...). Categories sort crops in Settings and reports; they do not change pages.</Hint>
        <Choice
          label="Crop category"
          value={draft.category_mode === "new" ? NEW : draft.category}
          options={[...categories, { value: NEW, label: "+ New category" }]}
          onChange={(v) => (v === NEW ? set({ category_mode: "new" }) : set({ category_mode: "existing", category: v }))}
        />
        {draft.category_mode === "new" && (
          <div className="grid gap-4 sm:grid-cols-2">
            <TextField id="cs-new-category" label="New category name" value={draft.new_category} onChange={(v) => set({ new_category: v })} placeholder="e.g. Herbs" />
            <div className="flex min-w-0 flex-col gap-1.5">
              <Label htmlFor="cs-new-category-parent">Inside (optional)</Label>
              <Picker
                id="cs-new-category-parent"
                label="Inside (optional)"
                value={draft.new_category_parent}
                onChange={(v) => set({ new_category_parent: v })}
                options={data.crop_categories.map((c) => c.name)}
                clearable
                clearLabel="Top level"
                placeholder="Top level"
              />
            </div>
          </div>
        )}
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-1.5">
          <Label htmlFor="cs-product">Product item (optional)</Label>
          <ItemField id="cs-product" value={draft.product} onChange={(v) => set({ product: v })} />
          <p className="text-[11.5px] text-[var(--sd-quiet)]">The item a harvest of the whole crop is stocked as. Pick one, or type a new name and it is made for you.</p>
        </div>
        <div className="flex min-w-0 flex-col gap-1.5">
          <Label htmlFor="cs-color">Colour</Label>
          <input id="cs-color" type="color" value={draft.color || "#3f7d3a"} onChange={(e) => set({ color: e.target.value })} className="h-9 w-16 cursor-pointer rounded border border-[var(--sd-line)] bg-transparent" />
          <p className="text-[11.5px] text-[var(--sd-quiet)]">Marks the crop on charts and maps.</p>
        </div>
      </div>
    </div>
  );
}

/** Step 2: join a crop group or make a new one (a crop is in one crop group). */
export function GroupStep({ draft, data, set }: StepProps) {
  const g = draft.new_group;
  const setNew = (patch: Partial<typeof g>) => set({ new_group: { ...g, ...patch } });
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Choice
        label="Crop group"
        value={draft.group_mode}
        options={[
          { value: "existing", label: "Join a crop group", disabled: data.sections.length === 0 },
          { value: "new", label: "Make a new crop group" },
        ]}
        onChange={(v) => set({ group_mode: v })}
      />
      {draft.group_mode === "existing" ? (
        data.sections.length === 0 ? (
          <Hint>There is no crop group yet: make one.</Hint>
        ) : (
          <div role="radiogroup" aria-label="Crop groups" className="grid gap-2 sm:grid-cols-2">
            {data.sections.map((s) => {
              const picked = draft.section === s.name;
              return (
                <button
                  key={s.name}
                  type="button"
                  role="radio"
                  aria-checked={picked}
                  aria-label={s.crop_name || s.name}
                  onClick={() => set({ section: s.name })}
                  className={cn(
                    "flex min-w-0 flex-col items-start gap-1 rounded-[var(--sd-radius)] border p-3 text-left",
                    picked ? "border-[var(--sd-ink)] bg-[var(--sd-bg-soft)]" : "border-[var(--sd-line)] hover:bg-[var(--sd-bg-soft)]",
                  )}
                >
                  <span className="flex items-center gap-2 text-[13.5px] font-semibold text-[var(--sd-ink)]">
                    {s.accent_color && <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: s.accent_color }} />}
                    {s.crop_name || s.name}
                  </span>
                  <span className="text-[12px] text-[var(--sd-muted)]">
                    {LAYOUT_LABELS[s.layout] ?? s.layout} · {s.crops.length ? `Holds ${s.crops.join(", ")}` : "No crops yet"}
                  </span>
                </button>
              );
            })}
          </div>
        )
      ) : (
        <div className="flex min-w-0 flex-col gap-4 rounded-[var(--sd-radius)] border border-[var(--sd-line)] p-4" data-testid="cs-new-group">
          <TextField id="cs-group-name" label="Crop group name" value={g.crop_name} onChange={(v) => setNew({ crop_name: v })} placeholder="e.g. Herbs" />
          <div className="flex min-w-0 flex-col gap-1.5">
            <span className="text-[13px] font-medium text-[var(--sd-ink)]">How its land is laid out</span>
            <Choice
              label="How its land is laid out"
              value={g.layout}
              options={(Object.keys(LAYOUT_LABELS) as Layout[]).map((l) => ({ value: l, label: LAYOUT_LABELS[l] }))}
              onChange={(v) => setNew({ layout: v })}
            />
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <TextField id="cs-group-parent-unit" label="A group of blocks is called (optional)" list="cs-unit-types" value={g.parent_unit_label} onChange={(v) => setNew({ parent_unit_label: v })} placeholder="e.g. Pivot or Farm" />
            <TextField id="cs-group-unit" label="One block is called" list="cs-unit-types" value={g.unit_label} onChange={(v) => setNew({ unit_label: v })} placeholder="e.g. Block, Greenhouse, Pond" />
            <TextField id="cs-group-sub-unit" label="Part of a block is called (optional)" list="cs-unit-types" value={g.sub_unit_label} onChange={(v) => setNew({ sub_unit_label: v })} placeholder="e.g. Bed or Row" />
          </div>
          <datalist id="cs-unit-types">
            {data.unit_types.map((u) => <option key={u} value={u} />)}
          </datalist>
          <Hint>The new crop group gets its own dashboard, plan and pages, in the crop's colour. A unit name that is not in use yet is added for you.</Hint>
        </div>
      )}
    </div>
  );
}
