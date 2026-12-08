import { useEffect, useMemo, useState } from "react";
import { Check, Plus } from "lucide-react";
import { HARVEST_UNITS } from "@/components/settings/FieldCropsPanel";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Picker } from "@/components/ui/picker";
import { setSectionCrops } from "@/lib/crop-properties-api";
import { isError } from "@/lib/frappe";
import { saveCrop, type OnboardingCrop, type OnboardingData } from "@/lib/onboarding-api";
import { cn } from "@/lib/utils";

/** The crops grouped by crop group, groups in tree order (sort_order, then name), crops by name. */
export function cropsByGroup(data: Pick<OnboardingData, "crops" | "crop_groups">): { group: string; crops: OnboardingCrop[] }[] {
  const order = new Map([...data.crop_groups].sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name)).map((g, i) => [g.name, i]));
  const groups = new Map<string, OnboardingCrop[]>();
  for (const c of [...data.crops].sort((a, b) => a.crop_name.localeCompare(b.crop_name))) {
    const g = c.crop_group || "Other";
    groups.set(g, [...(groups.get(g) ?? []), c]);
  }
  return [...groups.entries()]
    .sort(([a], [b]) => (order.get(a) ?? 999) - (order.get(b) ?? 999) || a.localeCompare(b))
    .map(([group, crops]) => ({ group, crops }));
}

/** A section's crop list with one crop ticked or unticked; order kept, the new crop goes last, no duplicates. */
export function toggled(list: string[], crop: string, on: boolean): string[] {
  const rest = list.filter((c) => c !== crop);
  return on ? [...rest, crop] : rest;
}

/**
 * Step 2: which crops each section holds. A crop may sit in several sections; moving a crop is unticking it in
 * one section and ticking it in another. Each tick is saved at once (set_section_crops).
 */
export function SectionCropsStep({ data, onChanged }: { data: OnboardingData; onChanged: () => void }) {
  const toast = useToast();
  const [placed, setPlaced] = useState<Record<string, string[]>>(() => Object.fromEntries(data.sections.map((s) => [s.name, s.crops])));
  const [adding, setAdding] = useState<string | null>(null);
  useEffect(() => setPlaced(Object.fromEntries(data.sections.map((s) => [s.name, s.crops]))), [data.sections]);
  const grouped = useMemo(() => cropsByGroup(data), [data]);
  const canEdit = data.can_edit;

  async function place(section: string, crop: string, on: boolean) {
    const before = placed[section] ?? [];
    const next = toggled(before, crop, on);
    setPlaced((p) => ({ ...p, [section]: next }));
    const r = await setSectionCrops(section, next);
    if (isError(r)) {
      setPlaced((p) => ({ ...p, [section]: before }));
      toast(r.error, "error");
      return;
    }
    onChanged();
  }

  if (!data.sections.length) return <p className="text-[13px] text-[var(--sd-muted)]">Add a crop group first.</p>;

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <p className="max-w-[68ch] text-[13px] text-[var(--sd-muted)]">
        Tick the crops each crop group grows. A crop can be in more than one crop group; to move one, untick it here and tick it there.
      </p>
      {data.sections.map((s) => {
        const mine = new Set(placed[s.name] ?? []);
        return (
          <section key={s.name} className="flex min-w-0 flex-col gap-3 rounded-[var(--sd-radius)] border border-[var(--sd-line-soft)] p-3" data-testid={`section-crops-${s.name}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-[13.5px] font-semibold text-[var(--sd-ink)]">
                {s.crop_name || s.name} <span className="font-normal text-[var(--sd-muted)]">· {mine.size} crop{mine.size === 1 ? "" : "s"}</span>
              </h4>
              {canEdit && (
                <Button variant="outline" size="sm" aria-label={`Add a crop to ${s.crop_name || s.name}`} onClick={() => setAdding(adding === s.name ? null : s.name)}>
                  <Plus className="h-3.5 w-3.5" /> Add a crop
                </Button>
              )}
            </div>
            {grouped.length === 0 && <p className="text-[12.5px] text-[var(--sd-muted)]">No crops yet. Add one.</p>}
            {grouped.map((g) => (
              <div key={g.group} className="flex min-w-0 flex-col gap-1.5">
                <span className="text-[11px] font-medium uppercase tracking-[0.1em] text-[var(--sd-quiet)]">{g.group}</span>
                <div className="flex flex-wrap gap-1.5">
                  {g.crops.map((c) => {
                    const on = mine.has(c.name);
                    return (
                      <button
                        key={c.name}
                        type="button"
                        aria-pressed={on}
                        aria-label={`${c.crop_name} in ${s.crop_name || s.name}`}
                        disabled={!canEdit}
                        onClick={() => void place(s.name, c.name, !on)}
                        className={cn(
                          "inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[12.5px] disabled:cursor-not-allowed",
                          on ? "border-[var(--sd-ink)] bg-[var(--sd-ink)] text-[var(--sd-card)]" : "border-[var(--sd-line)] text-[var(--sd-muted)] hover:bg-[var(--sd-bg-soft)]",
                        )}
                      >
                        {on && <Check className="h-3 w-3" />}
                        {c.crop_name}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
            {adding === s.name && (
              <NewCropForm
                groups={data.crop_groups.map((g) => g.name)}
                onCancel={() => setAdding(null)}
                onSaved={async (name) => {
                  setAdding(null);
                  await place(s.name, name, true);
                }}
              />
            )}
          </section>
        );
      })}
    </div>
  );
}

function NewCropForm({ groups, onCancel, onSaved }: { groups: string[]; onCancel: () => void; onSaved: (name: string) => void | Promise<void> }) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [group, setGroup] = useState("");
  const [uom, setUom] = useState("Kg");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  async function save() {
    if (!name.trim()) return setFailure("Give the crop a name.");
    if (!group) return setFailure("Choose the crop category.");
    setBusy(true);
    const r = await saveCrop({ crop_name: name.trim(), crop_group: group, harvest_uom: uom.trim() || null });
    setBusy(false);
    if (isError(r)) return setFailure(r.error);
    toast(`${name.trim()} added.`);
    await onSaved(r.name);
  }

  return (
    <div className="grid gap-3 rounded-[var(--sd-radius)] bg-[var(--sd-bg-soft)] p-3 sm:grid-cols-3" data-testid="new-crop-form">
      <div className="flex min-w-0 flex-col gap-1.5">
        <Label htmlFor="ob-crop-name">Crop name</Label>
        <Input id="ob-crop-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Cabbage" />
      </div>
      <div className="flex min-w-0 flex-col gap-1.5">
        <Label htmlFor="ob-crop-group">Crop category</Label>
        <Picker id="ob-crop-group" label="Crop category" value={group} onChange={setGroup} options={groups} />
      </div>
      <div className="flex min-w-0 flex-col gap-1.5">
        <Label htmlFor="ob-crop-uom">Harvest unit</Label>
        <Input id="ob-crop-uom" list="ob-crop-units" value={uom} onChange={(e) => setUom(e.target.value)} />
        <datalist id="ob-crop-units">
          {HARVEST_UNITS.map((u) => <option key={u} value={u} />)}
        </datalist>
      </div>
      {failure && <p role="alert" className="text-[12.5px] text-[var(--sd-sev-high)] sm:col-span-3">{failure}</p>}
      <div className="flex flex-wrap justify-end gap-2 sm:col-span-3">
        <Button variant="outline" size="sm" onClick={onCancel} disabled={busy}>Cancel</Button>
        <Button size="sm" onClick={() => void save()} disabled={busy}>{busy ? "Saving…" : "Add crop"}</Button>
      </div>
    </div>
  );
}
