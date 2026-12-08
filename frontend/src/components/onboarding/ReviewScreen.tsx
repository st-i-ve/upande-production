import { Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { PropertyDef } from "@/lib/crop-properties-api";
import type { OnboardingData } from "@/lib/onboarding-api";
import { LAYOUT_LABELS, STEP, labelOf, tickedKeys, type StepIndex } from "./shared";

/**
 * What an existing site's setup derived from its data: each section with its crops, and each crop's ticked
 * properties. Every part has an Edit button that opens the matching wizard step.
 */
export function ReviewScreen({
  data,
  catalog,
  onEdit,
}: {
  data: OnboardingData;
  catalog: PropertyDef[] | null;
  onEdit: (step: StepIndex, crop?: string) => void;
}) {
  const byName = new Map(data.crops.map((c) => [c.name, c]));
  const canEdit = data.can_edit;
  return (
    <div className="flex min-w-0 flex-col gap-4" data-testid="review">
      <p className="max-w-[68ch] text-[13px] text-[var(--sd-muted)]">
        This site already has data, so the setup was read from it. Check each crop group's crops and what each crop does; change anything that is wrong.
      </p>
      {data.sections.map((s) => (
        <section key={s.name} className="flex min-w-0 flex-col gap-3 rounded-[var(--sd-radius-lg)] bg-[var(--sd-card)] p-4 shadow-[var(--sd-shadow-1)]" data-testid={`review-section-${s.name}`}>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="flex items-center gap-2 text-[15px] font-semibold text-[var(--sd-ink)]">
                {s.accent_color && <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: s.accent_color }} />}
                {s.crop_name || s.name}
                {!Number(s.enabled) && <span className="rounded-full bg-[var(--sd-bg-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--sd-quiet)]">Disabled</span>}
              </h3>
              <p className="text-[12px] text-[var(--sd-muted)]">
                {LAYOUT_LABELS[s.layout] ?? s.layout} · {[s.parent_unit_label, s.unit_label, s.sub_unit_label].filter(Boolean).join(" › ")}
              </p>
            </div>
            {canEdit && (
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" size="sm" aria-label={`Edit crop group ${s.crop_name || s.name}`} onClick={() => onEdit(STEP.sections)}>
                  <Pencil className="h-3.5 w-3.5" /> Crop group
                </Button>
                <Button variant="outline" size="sm" aria-label={`Edit crops of ${s.crop_name || s.name}`} onClick={() => onEdit(STEP.crops)}>
                  <Pencil className="h-3.5 w-3.5" /> Crops
                </Button>
              </div>
            )}
          </div>
          {s.crops.length === 0 ? (
            <div className="flex flex-col gap-1">
              <p className="text-[12.5px] text-[var(--sd-muted)]">No crops placed in this crop group. Its pages follow the crop group's own settings:</p>
              <PropertyChips keys={tickedKeys(s.properties, catalog)} catalog={catalog} />
            </div>
          ) : (
            <ul className="flex flex-col divide-y divide-[var(--sd-line-soft)]">
              {s.crops.map((n) => {
                const c = byName.get(n);
                const keys = tickedKeys(c?.properties, catalog);
                return (
                  <li key={n} className="flex min-w-0 flex-col gap-1.5 py-2.5" data-testid={`review-crop-${n}`}>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[13.5px] font-medium text-[var(--sd-ink)]">{c?.crop_name ?? n}</span>
                      {canEdit && c && (
                        <div className="flex flex-wrap gap-2">
                          <Button variant="outline" size="sm" aria-label={`Edit properties of ${c.crop_name}`} onClick={() => onEdit(STEP.properties, n)}>
                            <Pencil className="h-3.5 w-3.5" /> Properties
                          </Button>
                          <Button variant="outline" size="sm" aria-label={`Edit settings of ${c.crop_name}`} onClick={() => onEdit(STEP.settings, n)}>
                            <Pencil className="h-3.5 w-3.5" /> Settings
                          </Button>
                          <Button variant="outline" size="sm" aria-label={`Edit sampling of ${c.crop_name}`} onClick={() => onEdit(STEP.sampling, n)}>
                            <Pencil className="h-3.5 w-3.5" /> Sampling
                          </Button>
                        </div>
                      )}
                    </div>
                    <PropertyChips keys={keys} catalog={catalog} />
                    {(c?.sub_crops ?? []).map((sc) => (
                      <div key={sc.name} className="flex min-w-0 flex-col gap-1 pl-3">
                        <span className="text-[12.5px] text-[var(--sd-ink)]">{sc.sub_crop_name || sc.name}</span>
                        <PropertyChips keys={tickedKeys(sc.properties, catalog)} catalog={catalog} />
                      </div>
                    ))}
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      ))}
    </div>
  );
}

function PropertyChips({ keys, catalog }: { keys: string[]; catalog: PropertyDef[] | null }) {
  if (!keys.length) return <span className="text-[12px] text-[var(--sd-quiet)]">No properties ticked.</span>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {keys.map((k) => (
        <span key={k} className="rounded-full bg-[var(--sd-bg-soft)] px-2 py-0.5 text-[11.5px] text-[var(--sd-ink)]">
          {labelOf(catalog, k)}
        </span>
      ))}
    </div>
  );
}
