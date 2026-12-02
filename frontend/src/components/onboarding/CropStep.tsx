import { useEffect } from "react";
import type { PropertyDef } from "@/lib/crop-properties-api";
import type { OnboardingCrop } from "@/lib/onboarding-api";
import { cn } from "@/lib/utils";
import { CropPropertiesEditor, type EditorMode } from "./CropPropertiesEditor";

/**
 * Steps 3 and 4: one crop at a time, chosen from a row of pills, with its properties ("properties") or only the
 * settings its ticks unlock ("settings").
 */
export function CropStep({
  crops,
  mode,
  catalog,
  selected,
  onSelect,
  onSaved,
  intro,
  empty,
}: {
  crops: OnboardingCrop[];
  mode: Extract<EditorMode, "properties" | "settings">;
  catalog: PropertyDef[] | null;
  selected: string | null;
  onSelect: (name: string) => void;
  onSaved: () => void;
  intro: string;
  empty: string;
}) {
  const current = crops.find((c) => c.name === selected) ?? crops[0] ?? null;
  useEffect(() => {
    if (current && current.name !== selected) onSelect(current.name);
  }, [current, selected, onSelect]);

  if (!crops.length) return <p className="text-[13px] text-[var(--sd-muted)]">{empty}</p>;
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <p className="max-w-[68ch] text-[13px] text-[var(--sd-muted)]">{intro}</p>
      <div role="tablist" aria-label="Crop" className="flex flex-wrap gap-1.5">
        {crops.map((c) => (
          <button
            key={c.name}
            type="button"
            role="tab"
            aria-selected={current?.name === c.name}
            onClick={() => onSelect(c.name)}
            className={cn(
              "rounded-full border px-3 py-1 text-[12.5px]",
              current?.name === c.name ? "border-[var(--sd-ink)] bg-[var(--sd-ink)] text-[var(--sd-card)]" : "border-[var(--sd-line)] text-[var(--sd-muted)] hover:bg-[var(--sd-bg-soft)]",
            )}
          >
            {c.crop_name}
          </button>
        ))}
      </div>
      {current && <CropPropertiesEditor key={`${mode}:${current.name}`} fieldCrop={current.name} mode={mode} catalog={catalog} onSaved={onSaved} />}
    </div>
  );
}
