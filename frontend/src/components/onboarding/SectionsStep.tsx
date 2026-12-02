import { useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { isError } from "@/lib/frappe";
import { saveSection, type Layout, type OnboardingData, type OnboardingSection } from "@/lib/onboarding-api";
import { cn } from "@/lib/utils";
import { LAYOUT_LABELS } from "./shared";

/** The problem with a section form, or null. Exported for the tests. */
export function sectionProblem(f: { crop_name: string; unit_label: string }): string | null {
  if (!f.crop_name.trim()) return "Give the section a name.";
  if (!f.unit_label.trim()) return "Say what one unit of this section is called (for example Block or Greenhouse).";
  return null;
}

/** Step 1: the farm's sections (the groupings with their own dashboard), their layout and what their units are called. */
export function SectionsStep({ data, onChanged }: { data: OnboardingData; onChanged: () => void }) {
  // undefined: no form; null: a new section; otherwise the one being edited
  const [editing, setEditing] = useState<OnboardingSection | null | undefined>(data.sections.length ? undefined : null);
  const canEdit = data.can_edit;

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <p className="max-w-[68ch] text-[13px] text-[var(--sd-muted)]">
        A section is a part of the farm run as one unit, with its own dashboard, blocks and team. Crops are placed in sections in the next step.
      </p>
      {data.sections.length > 0 && (
        <ul className="flex flex-col gap-2" data-testid="sections">
          {data.sections.map((s) => (
            <li key={s.name} className="flex min-w-0 flex-wrap items-center justify-between gap-2 rounded-[var(--sd-radius)] border border-[var(--sd-line-soft)] px-3 py-2.5">
              <div className="min-w-0">
                <div className="flex items-center gap-2 text-[13.5px] font-medium text-[var(--sd-ink)]">
                  {s.accent_color && <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: s.accent_color }} />}
                  <span className="truncate">{s.crop_name || s.name}</span>
                </div>
                <div className="text-[12px] text-[var(--sd-muted)]">
                  {LAYOUT_LABELS[s.layout] ?? s.layout} · {[s.parent_unit_label, s.unit_label, s.sub_unit_label].filter(Boolean).join(" › ")}
                </div>
              </div>
              {canEdit && (
                <Button variant="outline" size="sm" aria-label={`Edit section ${s.crop_name || s.name}`} onClick={() => setEditing(s)}>
                  <Pencil className="h-3.5 w-3.5" /> Edit
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {editing !== undefined && canEdit ? (
        <SectionForm
          key={editing?.name ?? "new"}
          section={editing}
          unitTypes={data.unit_types}
          onCancel={data.sections.length ? () => setEditing(undefined) : undefined}
          onSaved={() => {
            setEditing(undefined);
            onChanged();
          }}
        />
      ) : (
        canEdit && (
          <div>
            <Button variant="outline" size="sm" onClick={() => setEditing(null)}>
              <Plus className="h-3.5 w-3.5" /> Add a section
            </Button>
          </div>
        )
      )}
    </div>
  );
}

function SectionForm({ section, unitTypes, onCancel, onSaved }: { section: OnboardingSection | null; unitTypes: string[]; onCancel?: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [name, setName] = useState(section?.crop_name ?? "");
  const [layout, setLayout] = useState<Layout>(section?.layout ?? "fields");
  const [group, setGroup] = useState(section?.parent_unit_label ?? "");
  const [unit, setUnit] = useState(section?.unit_label ?? "");
  const [part, setPart] = useState(section?.sub_unit_label ?? "");
  const [color, setColor] = useState(section?.accent_color ?? "");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  async function save() {
    const problem = sectionProblem({ crop_name: name, unit_label: unit });
    if (problem) return setFailure(problem);
    setBusy(true);
    const r = await saveSection({
      ...(section ? { name: section.name } : {}),
      crop_name: section?.crop_name ?? name.trim(),
      layout,
      parent_unit_label: group.trim() || null,
      unit_label: unit.trim(),
      sub_unit_label: part.trim() || null,
      ...(color ? { accent_color: color } : {}),
    });
    setBusy(false);
    if (isError(r)) return setFailure(r.error);
    toast(`${section?.crop_name ?? name.trim()} saved.`);
    onSaved();
  }

  return (
    <div className="flex min-w-0 flex-col gap-4 rounded-[var(--sd-radius)] border border-[var(--sd-line)] p-4" data-testid="section-form">
      <h4 className="text-[13.5px] font-semibold text-[var(--sd-ink)]">{section ? `Edit ${section.crop_name}` : "New section"}</h4>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-1.5 sm:col-span-2">
          <Label htmlFor="ob-section-name">Section name</Label>
          <Input id="ob-section-name" value={name} disabled={!!section} onChange={(e) => setName(e.target.value)} placeholder="e.g. Greenhouses" />
        </div>
        <div className="flex min-w-0 flex-col gap-1.5 sm:col-span-2">
          <span className="text-[13px] font-medium text-[var(--sd-ink)]" id="ob-layout-label">How the section is laid out</span>
          <div role="radiogroup" aria-labelledby="ob-layout-label" className="flex flex-wrap gap-2">
            {(Object.keys(LAYOUT_LABELS) as Layout[]).map((l) => (
              <button
                key={l}
                type="button"
                role="radio"
                aria-checked={layout === l}
                onClick={() => setLayout(l)}
                className={cn(
                  "rounded-full border px-3 py-1.5 text-[12.5px]",
                  layout === l ? "border-[var(--sd-ink)] bg-[var(--sd-ink)] text-[var(--sd-card)]" : "border-[var(--sd-line)] text-[var(--sd-muted)] hover:bg-[var(--sd-bg-soft)]",
                )}
              >
                {LAYOUT_LABELS[l]}
              </button>
            ))}
          </div>
        </div>
        <UnitField id="ob-group" label="A group of units is called (optional)" value={group} onChange={setGroup} placeholder="e.g. Pivot or Farm" />
        <UnitField id="ob-unit" label="One unit is called" value={unit} onChange={setUnit} placeholder="e.g. Block or Greenhouse" />
        <UnitField id="ob-part" label="Part of a unit is called (optional)" value={part} onChange={setPart} placeholder="e.g. Bed or Row" />
        <div className="flex min-w-0 flex-col gap-1.5">
          <Label htmlFor="ob-color">Colour (optional)</Label>
          <input id="ob-color" type="color" value={color || "#3f7d3a"} onChange={(e) => setColor(e.target.value)} className="h-9 w-16 cursor-pointer rounded border border-[var(--sd-line)] bg-transparent" />
        </div>
      </div>
      <datalist id="ob-unit-types">
        {unitTypes.map((u) => <option key={u} value={u} />)}
      </datalist>
      <p className="text-[11.5px] text-[var(--sd-quiet)]">Pick a name already in use or type a new one; a new name is added for you.</p>
      {failure && <p role="alert" className="text-[12.5px] text-[var(--sd-sev-high)]">{failure}</p>}
      <div className="flex flex-wrap justify-end gap-2">
        {onCancel && <Button variant="outline" onClick={onCancel} disabled={busy}>Cancel</Button>}
        <Button onClick={() => void save()} disabled={busy}>{busy ? "Saving…" : "Save section"}</Button>
      </div>
    </div>
  );
}

function UnitField({ id, label, value, onChange, placeholder }: { id: string; label: string; value: string; onChange: (v: string) => void; placeholder: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} list="ob-unit-types" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} />
    </div>
  );
}
