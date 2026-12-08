import { useMemo, useState } from "react";
import { Plus } from "lucide-react";
import { ItemField } from "@/components/cycles/ItemField";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Picker } from "@/components/ui/picker";
import { isError } from "@/lib/frappe";
import type { OnboardingData } from "@/lib/onboarding-api";
import { saveVariety } from "@/lib/varieties-api";

interface Added {
  name: string;
  section: string;
  crop: string;
  sub_crop: string;
}

/** Step 5: add varieties one by one (name, section, crop, sub-crop when the crop has any, item). */
export function VarietiesStep({ data }: { data: OnboardingData }) {
  const toast = useToast();
  const [section, setSection] = useState(data.sections[0]?.name ?? "");
  const [crop, setCrop] = useState("");
  const [sub, setSub] = useState("");
  const [name, setName] = useState("");
  const [item, setItem] = useState("");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [added, setAdded] = useState<Added[]>([]);

  const cropsHere = useMemo(() => {
    const placed = data.sections.find((s) => s.name === section)?.crops ?? [];
    const list = placed.length ? data.crops.filter((c) => placed.includes(c.name)) : data.crops;
    return list;
  }, [data, section]);
  const cropRow = data.crops.find((c) => c.name === crop);
  const subs = cropRow?.sub_crops ?? [];
  const canEdit = data.can_edit;

  async function add() {
    if (!name.trim()) return setFailure("Give the variety a name.");
    if (!section) return setFailure("Choose the crop group.");
    if (!crop) return setFailure("Choose the crop.");
    if (subs.length && !sub) return setFailure(`Choose the sub-crop of ${cropRow?.crop_name ?? crop}.`);
    setBusy(true);
    const r = await saveVariety({
      variety_name: name.trim(),
      crop: section,
      field_crop: crop,
      ...(sub ? { sub_crop: sub } : {}),
      ...(item.trim() ? { item: item.trim() } : {}),
    });
    setBusy(false);
    if (isError(r)) return setFailure(r.error);
    setFailure(null);
    toast(`${name.trim()} added.`);
    setAdded((a) => [...a, { name: r.name, section, crop, sub_crop: sub }]);
    setName("");
    setItem("");
  }

  const sectionName = (n: string) => data.sections.find((s) => s.name === n)?.crop_name || n;
  const cropName = (n: string) => data.crops.find((c) => c.name === n)?.crop_name || n;

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <p className="max-w-[68ch] text-[13px] text-[var(--sd-muted)]">
        Add the varieties you grow. To bring in many at once, use the bulk import in Settings › Varieties. You can skip this step and add them later.
      </p>
      {canEdit && (
        <div className="grid gap-3 rounded-[var(--sd-radius)] border border-[var(--sd-line-soft)] p-3 sm:grid-cols-2" data-testid="variety-form">
          <div className="flex min-w-0 flex-col gap-1.5">
            <Label htmlFor="ob-var-name">Variety name</Label>
            <Input id="ob-var-name" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="flex min-w-0 flex-col gap-1.5">
            <Label htmlFor="ob-var-section">Crop group</Label>
            <Picker
              id="ob-var-section"
              label="Crop group"
              value={section}
              onChange={(v) => {
                setSection(v);
                setCrop("");
                setSub("");
              }}
              options={data.sections.map((s) => ({ value: s.name, label: s.crop_name || s.name }))}
            />
          </div>
          <div className="flex min-w-0 flex-col gap-1.5">
            <Label htmlFor="ob-var-crop">Crop</Label>
            <Picker
              id="ob-var-crop"
              label="Crop"
              value={crop}
              onChange={(v) => {
                setCrop(v);
                setSub("");
              }}
              options={cropsHere.map((c) => ({ value: c.name, label: c.crop_name, group: c.crop_group ?? undefined }))}
            />
          </div>
          {subs.length > 0 && (
            <div className="flex min-w-0 flex-col gap-1.5">
              <Label htmlFor="ob-var-sub">Sub-crop</Label>
              <Picker id="ob-var-sub" label="Sub-crop" value={sub} onChange={setSub} options={subs.map((s) => ({ value: s.name, label: s.sub_crop_name || s.name }))} />
            </div>
          )}
          <div className="flex min-w-0 flex-col gap-1.5 sm:col-span-2">
            <Label htmlFor="ob-var-item">Stock item (optional here)</Label>
            <ItemField id="ob-var-item" value={item} onChange={setItem} />
          </div>
          {failure && <p role="alert" className="text-[12.5px] text-[var(--sd-sev-high)] sm:col-span-2">{failure}</p>}
          <div className="flex justify-end sm:col-span-2">
            <Button size="sm" onClick={() => void add()} disabled={busy}>
              <Plus className="h-3.5 w-3.5" /> {busy ? "Adding…" : "Add variety"}
            </Button>
          </div>
        </div>
      )}
      {added.length > 0 && (
        <ul className="flex flex-col gap-1" data-testid="added-varieties">
          {added.map((a) => (
            <li key={a.name} className="text-[13px] text-[var(--sd-ink)]">
              {a.name} <span className="text-[var(--sd-muted)]">· {sectionName(a.section)} · {cropName(a.crop)}{a.sub_crop ? ` · ${a.sub_crop}` : ""}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
