import { SettingInput, TableEditor } from "@/components/onboarding/CropPropertiesEditor";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { CropProperty } from "@/lib/crop-properties-api";
import type { CropSetupData } from "@/lib/crop-setup-api";
import { cn } from "@/lib/utils";
import type { Draft } from "./model";

/** What every step gets: the draft, what the site offers, and a shallow patch of the draft. */
export interface StepProps {
  draft: Draft;
  data: CropSetupData;
  set: (patch: Partial<Draft>) => void;
}

/** A row of pill radios (the onboarding's layout picker). */
export function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string; disabled?: boolean; title?: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-2">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          disabled={o.disabled}
          title={o.title}
          onClick={() => onChange(o.value)}
          className={cn(
            "rounded-full border px-3 py-1.5 text-[12.5px] disabled:cursor-not-allowed disabled:opacity-40",
            value === o.value
              ? "border-[var(--sd-ink)] bg-[var(--sd-ink)] text-[var(--sd-card)]"
              : "border-[var(--sd-line)] text-[var(--sd-muted)] hover:bg-[var(--sd-bg-soft)]",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function TextField({
  id,
  label,
  value,
  onChange,
  placeholder,
  hint,
  list,
  numeric,
  type,
  className,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  hint?: string;
  list?: string;
  numeric?: boolean;
  type?: string;
  className?: string;
}) {
  return (
    <div className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        type={type}
        list={list}
        value={value}
        placeholder={placeholder}
        inputMode={numeric ? "decimal" : undefined}
        className={numeric ? "tabular-nums" : undefined}
        onChange={(e) => onChange(e.target.value)}
      />
      {hint && <p className="text-[11.5px] text-[var(--sd-quiet)]">{hint}</p>}
    </div>
  );
}

export function Hint({ children }: { children: React.ReactNode }) {
  return <p className="max-w-[68ch] text-[12.5px] text-[var(--sd-muted)]">{children}</p>;
}

/**
 * The settings and tables of some ticked properties, filled into the draft (Settings > Crop properties' own inputs).
 * A setting the user has not touched shows the blank crop's default and is not sent.
 */
export function PropertySettings({ properties, draft, set, uom }: { properties: CropProperty[]; draft: Draft; set: StepProps["set"]; uom: string }) {
  if (!properties.length) return null;
  return (
    <div className="flex flex-col gap-4">
      {properties.map((p) => (
        <div key={p.key} className="flex flex-col gap-3 rounded-[var(--sd-radius)] bg-[var(--sd-bg-soft)] p-3" data-testid={`setup-settings-${p.key}`}>
          <h4 className="text-[13px] font-semibold text-[var(--sd-ink)]">{p.label}</h4>
          {p.settings.length > 0 && (
            <div className="grid gap-3 sm:grid-cols-2">
              {p.settings.map((s) => (
                <SettingInput
                  key={s.fieldname}
                  idPrefix="crop-setup"
                  field={s.fieldname === "content_per_container" ? { ...s, unit: uom || s.unit } : s}
                  value={s.fieldname in draft.values ? draft.values[s.fieldname] : s.value}
                  onChange={(v) => set({ values: { ...draft.values, [s.fieldname]: v } })}
                />
              ))}
            </div>
          )}
          {p.tables.map((t) => (
            <TableEditor
              key={t.fieldname}
              table={t}
              rows={draft.tables[t.fieldname] ?? t.rows}
              onChange={(rows) => set({ tables: { ...draft.tables, [t.fieldname]: rows } })}
            />
          ))}
        </div>
      ))}
    </div>
  );
}
