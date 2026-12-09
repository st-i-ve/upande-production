import { useEffect, useState } from "react";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { isError } from "@/lib/frappe";
import { setLabourTerm, type LabourTerm } from "@/lib/labour-term";
import { saveLabourSettings } from "@/lib/labourpay-api";

/**
 * "What do you call your casual labourers?": the farm's own word (free text, Upande Production Settings > Labour
 * Term) and the word for one of them. Asked in the setup wizard and kept editable in Settings > Labour. A blank
 * singular is worked out from the plural on the server. Saving updates every label in the app at once.
 */
export function LabourTermForm({ term, canEdit, onSaved }: { term: LabourTerm; canEdit: boolean; onSaved?: (t: LabourTerm) => void }) {
  const toast = useToast();
  const [plural, setPlural] = useState(term.plural);
  const [singular, setSingular] = useState(term.singular);
  const [touched, setTouched] = useState(false);
  const [saved, setSaved] = useState(term);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setPlural(term.plural);
    setSingular(term.singular);
    setTouched(false);
    setSaved(term);
  }, [term]);

  // Until the singular is typed, a new plural sends a blank singular (the server works it out).
  const shownSingular = touched ? singular : plural.trim() === saved.plural ? saved.singular : "";
  const dirty = plural.trim() !== saved.plural || shownSingular.trim() !== saved.singular;

  async function save() {
    setSaving(true);
    const r = await saveLabourSettings({ labour_term: plural.trim(), labour_term_singular: shownSingular.trim() });
    setSaving(false);
    if (isError(r)) return void toast(r.error, "error");
    const next = r.term ?? { plural: plural.trim(), singular: shownSingular.trim() || plural.trim() };
    setLabourTerm(next);
    setSaved(next);
    setPlural(next.plural);
    setSingular(next.singular);
    setTouched(false);
    toast(`Saved. This farm's word is now ${next.plural}.`);
    onSaved?.(next);
  }

  return (
    <div className="flex flex-col gap-3" data-testid="labour-term-form">
      <div className="grid gap-4 md:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="labour-term-plural">What do you call your casual labourers?</Label>
          <Input
            id="labour-term-plural"
            value={plural}
            maxLength={60}
            disabled={!canEdit}
            placeholder="Casual Labourers"
            onChange={(e) => setPlural(e.target.value)}
          />
          <p className="text-[12px] text-[var(--sd-quiet)]">In the plural, for example Casual Labourers or Value Adders. Every screen and heading uses it.</p>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="labour-term-singular">And one of them?</Label>
          <Input
            id="labour-term-singular"
            value={shownSingular}
            maxLength={60}
            disabled={!canEdit}
            placeholder="Worked out from the word above"
            onChange={(e) => {
              setTouched(true);
              setSingular(e.target.value);
            }}
          />
          <p className="text-[12px] text-[var(--sd-quiet)]">For example Value Adder. Leave blank to work it out.</p>
        </div>
      </div>
      {canEdit && (
        <div className="flex justify-end">
          <Button type="button" size="sm" onClick={() => void save()} disabled={!dirty || !plural.trim() || saving}>
            {saving ? "Saving" : "Save the word"}
          </Button>
        </div>
      )}
    </div>
  );
}
