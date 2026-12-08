import { Plus, Trash2 } from "lucide-react";
import { ItemField } from "@/components/cycles/ItemField";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { METHOD_FIELDS, fieldLabel, type VarietyDraft } from "./model";
import { Hint, TextField, type StepProps } from "./parts";

/** Step 7: the crop's varieties, each with its item and, for the forecast's figures, its own yields (blank = the
 *  crop's). */
export function CropVarietiesStep({ draft, set }: StepProps) {
  const method = draft.forecast.method;
  const fields = method ? METHOD_FIELDS[method] : [];
  const rows = draft.varieties;
  const put = (i: number, patch: Partial<VarietyDraft>) => set({ varieties: rows.map((v, j) => (j === i ? { ...v, ...patch } : v)) });
  return (
    <div className="flex min-w-0 flex-col gap-4">
      {method === "Manual" && <Hint>A manual forecast needs no variety; add the ones you grow if you have them.</Hint>}
      <ol className="flex flex-col gap-3">
        {rows.map((v, i) => (
          <li key={i} className="flex min-w-0 flex-col gap-3 rounded-[var(--sd-radius)] border border-[var(--sd-line)] p-3" data-testid={`cs-variety-${i}`}>
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField id={`cs-variety-name-${i}`} label={`Variety ${i + 1} name`} value={v.variety_name} onChange={(x) => put(i, { variety_name: x })} placeholder="e.g. Genovese" />
              <div className="flex min-w-0 flex-col gap-1.5">
                <Label htmlFor={`cs-variety-item-${i}`}>Item (optional)</Label>
                <ItemField id={`cs-variety-item-${i}`} value={v.item} onChange={(x) => put(i, { item: x })} />
                <p className="text-[11.5px] text-[var(--sd-quiet)]">Blank: an item named after the variety is made.</p>
              </div>
            </div>
            {fields.length > 0 && (
              <div className="grid gap-3 sm:grid-cols-3">
                {fields.map((f) => (
                  <TextField
                    key={f}
                    id={`cs-variety-${f}-${i}`}
                    label={fieldLabel(f, draft.harvest_uom)}
                    numeric
                    value={v.figures[f] ?? ""}
                    placeholder={draft.forecast.figures[f] ? `${draft.forecast.figures[f]} (the crop's)` : "As the crop"}
                    onChange={(x) => put(i, { figures: { ...v.figures, [f]: x } })}
                  />
                ))}
              </div>
            )}
            {rows.length > 1 && (
              <div className="flex justify-end">
                <Button variant="outline" size="sm" aria-label={`Remove variety ${i + 1}`} onClick={() => set({ varieties: rows.filter((_, j) => j !== i) })}>
                  <Trash2 className="h-3.5 w-3.5" /> Remove
                </Button>
              </div>
            )}
          </li>
        ))}
      </ol>
      <div>
        <Button variant="outline" size="sm" onClick={() => set({ varieties: [...rows, { variety_name: "", item: "", figures: {} }] })}>
          <Plus className="h-3.5 w-3.5" /> Add a variety
        </Button>
      </div>
    </div>
  );
}
