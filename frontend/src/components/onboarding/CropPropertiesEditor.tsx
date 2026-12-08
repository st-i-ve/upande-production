import { useCallback, useEffect, useMemo, useState } from "react";
import { Lock, Plus, Trash2 } from "lucide-react";
import { RowsSkeleton } from "@/components/Loading";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Picker } from "@/components/ui/picker";
import { Switch } from "@/components/ui/switch";
import {
  getCropProperties,
  saveCropProperties,
  saveSubCropOverrides,
  type CropProperties,
  type CropProperty,
  type Override,
  type PropertyDef,
  type SettingField,
  type SettingTable,
  type TableColumn,
  type TableRow,
} from "@/lib/crop-properties-api";
import { isError } from "@/lib/frappe";
import { cn } from "@/lib/utils";

/**
 * What the editor shows:
 * - "full": the property ticks, and under each ticked one only the settings it unlocks (Settings > Crop properties)
 * - "properties": the ticks and the sub-crop overrides only (wizard step 3)
 * - "settings": only the settings of the ticked properties, no ticks (wizard step 4)
 */
export type EditorMode = "full" | "properties" | "settings";

const NUMBER_TYPES = new Set(["Int", "Float", "Currency", "Percent"]);
const OVERRIDES: { value: Override; label: string }[] = [
  { value: "", label: "As crop" },
  { value: "Yes", label: "Yes" },
  { value: "No", label: "No" },
];

/** A select field's options, without the blank first line Frappe uses for "nothing chosen". */
export function selectOptions(options: string | null | undefined): { values: string[]; clearable: boolean } {
  const lines = (options ?? "").split("\n");
  return { values: lines.map((l) => l.trim()).filter(Boolean), clearable: lines.some((l) => !l.trim()) };
}

/** The value a setting is saved as: numbers as numbers (blank is null), checks as 0/1, the rest as typed. */
export function coerce(fieldtype: string, v: unknown): unknown {
  if (NUMBER_TYPES.has(fieldtype)) {
    if (v === "" || v === null || v === undefined) return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }
  if (fieldtype === "Check") return v ? 1 : 0;
  return v ?? null;
}

/** True when a property has something to fill in. */
export const hasSettings = (p: Pick<CropProperty, "settings" | "tables">) => p.settings.length > 0 || p.tables.length > 0;

/**
 * One crop's properties and the settings they unlock. Each tick shows ONLY its own settings; sub-crops may
 * override a tick (As crop / Yes / No) but never a setting. Read-only when the server says the user cannot edit.
 */
export function CropPropertiesEditor({
  fieldCrop,
  mode = "full",
  catalog,
  onSaved,
}: {
  fieldCrop: string;
  mode?: EditorMode;
  /** The property catalog; its labels win over the ones get_crop_properties sends. */
  catalog?: PropertyDef[] | null;
  onSaved?: () => void;
}) {
  const toast = useToast();
  const [data, setData] = useState<CropProperties | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [ticks, setTicks] = useState<Record<string, 0 | 1>>({});
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [tables, setTables] = useState<Record<string, TableRow[]>>({});
  const [overrides, setOverrides] = useState<Record<string, Record<string, Override>>>({});
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setFailure(null);
    const r = await getCropProperties(fieldCrop);
    if (isError(r)) {
      setFailure(r.error);
      setData(null);
      return;
    }
    setData(r);
    setTicks(Object.fromEntries(r.properties.map((p) => [p.key, p.value ? 1 : 0])));
    setValues(Object.fromEntries(r.properties.flatMap((p) => p.settings.map((s) => [s.fieldname, s.value ?? null]))));
    setTables(Object.fromEntries(r.properties.flatMap((p) => p.tables.map((t) => [t.fieldname, t.rows.map((row) => ({ ...row }))]))));
    setOverrides(Object.fromEntries(r.sub_crops.map((s) => [s.name, { ...s.overrides }])));
  }, [fieldCrop]);

  useEffect(() => {
    setData(null);
    void load();
  }, [load]);

  const labels = useMemo(() => Object.fromEntries((catalog ?? []).map((c) => [c.key, c.label])), [catalog]);
  const label = (p: { key: string; label: string }) => labels[p.key] ?? p.label;

  if (failure) return <p role="alert" className="text-[13px] text-[var(--sd-sev-high)]">{failure}</p>;
  if (!data) return <RowsSkeleton rows={4} />;

  const canEdit = !!data.can_edit;
  const ticked = data.properties.filter((p) => ticks[p.key]);
  const shown = mode === "settings" ? ticked.filter(hasSettings) : data.properties;

  async function save() {
    if (!data) return;
    setBusy(true);
    const payload: Parameters<typeof saveCropProperties>[1] = {};
    if (mode !== "settings") payload.properties = { ...ticks };
    if (mode !== "properties") {
      const on = data.properties.filter((p) => ticks[p.key]);
      payload.values = Object.fromEntries(on.flatMap((p) => p.settings.map((s) => [s.fieldname, coerce(s.fieldtype, values[s.fieldname])])));
      payload.tables = Object.fromEntries(
        on.flatMap((p) =>
          p.tables.map((t) => [
            t.fieldname,
            (tables[t.fieldname] ?? []).map((row) => Object.fromEntries(t.columns.map((c) => [c.fieldname, coerce(c.fieldtype, row[c.fieldname])]))),
          ]),
        ),
      );
    }
    const r = await saveCropProperties(data.crop, payload);
    if (isError(r)) {
      setBusy(false);
      toast(r.error, "error");
      return;
    }
    if (mode !== "settings") {
      for (const s of data.sub_crops) {
        const next = overrides[s.name] ?? {};
        const changed = Object.keys({ ...s.overrides, ...next }).some((k) => (next[k] ?? "") !== (s.overrides[k] ?? ""));
        if (!changed) continue;
        const o = await saveSubCropOverrides(s.name, next);
        if (isError(o)) {
          setBusy(false);
          toast(o.error, "error");
          return;
        }
      }
    }
    setBusy(false);
    toast(`${data.crop_name} saved.`);
    await load();
    onSaved?.();
  }

  return (
    <div className="flex min-w-0 flex-col gap-4" data-testid={`crop-properties-${data.crop}`}>
      {!canEdit && (
        <div role="note" className="flex items-center gap-2 rounded-[var(--sd-radius-toast)] bg-[var(--sd-alert-info)] px-3 py-2 text-[12.5px] text-[var(--sd-ink)]">
          <Lock className="h-3.5 w-3.5 shrink-0 text-[var(--sd-quiet)]" />
          You can read these properties but not change them.
        </div>
      )}

      {mode === "settings" && shown.length === 0 && (
        <p className="text-[13px] text-[var(--sd-muted)]">Nothing to fill in: none of {data.crop_name}'s ticked properties has settings.</p>
      )}

      <ul className="flex flex-col divide-y divide-[var(--sd-line-soft)]">
        {shown.map((p) => {
          const on = !!ticks[p.key];
          const id = `prop-${data.crop}-${p.key}`;
          return (
            <li key={p.key} className="flex flex-col gap-3 py-3" data-testid={`property-${p.key}`}>
              {mode === "settings" ? (
                <h4 className="text-[13px] font-semibold text-[var(--sd-ink)]">{label(p)}</h4>
              ) : (
                <label htmlFor={id} className="flex items-center justify-between gap-3">
                  <span className="text-[13px] font-medium text-[var(--sd-ink)]">{label(p)}</span>
                  <Switch
                    id={id}
                    aria-label={label(p)}
                    checked={on}
                    disabled={!canEdit}
                    onCheckedChange={(c) => setTicks((t) => ({ ...t, [p.key]: c ? 1 : 0 }))}
                  />
                </label>
              )}
              {on && mode !== "properties" && hasSettings(p) && (
                <div className={cn("flex flex-col gap-3", mode === "full" && "rounded-[var(--sd-radius)] bg-[var(--sd-bg-soft)] p-3")} data-testid={`settings-${p.key}`}>
                  {p.settings.length > 0 && (
                    <div className="grid gap-3 sm:grid-cols-2">
                      {p.settings.map((s) => (
                        <SettingInput
                          key={s.fieldname}
                          idPrefix={data.crop}
                          field={s}
                          value={values[s.fieldname]}
                          disabled={!canEdit}
                          onChange={(v) => setValues((cur) => ({ ...cur, [s.fieldname]: v }))}
                        />
                      ))}
                    </div>
                  )}
                  {p.tables.map((t) => (
                    <TableEditor
                      key={t.fieldname}
                      table={t}
                      rows={tables[t.fieldname] ?? []}
                      disabled={!canEdit}
                      onChange={(rows) => setTables((cur) => ({ ...cur, [t.fieldname]: rows }))}
                    />
                  ))}
                </div>
              )}
            </li>
          );
        })}
      </ul>

      {mode !== "settings" && data.sub_crops.length > 0 && (
        <div className="flex flex-col gap-2" data-testid="sub-crop-overrides">
          <h4 className="text-[12px] font-medium uppercase tracking-[0.1em] text-[var(--sd-quiet)]">Sub-crops (blank = as the crop)</h4>
          {data.sub_crops.map((s) => (
            <div key={s.name} className="flex min-w-0 flex-col gap-2 rounded-[var(--sd-radius)] border border-[var(--sd-line-soft)] p-3">
              <span className="text-[13px] font-medium text-[var(--sd-ink)]">{s.sub_crop_name || s.name}</span>
              <div className="grid gap-2 sm:grid-cols-2">
                {data.properties.map((p) => (
                  <div key={p.key} className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-[12.5px] text-[var(--sd-muted)]">{label(p)}</span>
                    <Segmented
                      label={`${s.sub_crop_name || s.name}: ${label(p)}`}
                      value={overrides[s.name]?.[p.key] ?? ""}
                      disabled={!canEdit}
                      onChange={(v) => setOverrides((cur) => ({ ...cur, [s.name]: { ...(cur[s.name] ?? {}), [p.key]: v } }))}
                    />
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {canEdit && (mode !== "settings" || shown.length > 0) && (
        <div className="flex justify-end">
          <Button size="sm" onClick={() => void save()} disabled={busy}>
            {busy ? "Saving…" : `Save ${data.crop_name}`}
          </Button>
        </div>
      )}
    </div>
  );
}

function Segmented({ label, value, onChange, disabled }: { label: string; value: Override; onChange: (v: Override) => void; disabled?: boolean }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-full border border-[var(--sd-line)] p-0.5">
      {OVERRIDES.map((o) => (
        <button
          key={o.value || "inherit"}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          disabled={disabled}
          onClick={() => onChange(o.value)}
          className={cn(
            "rounded-full px-2.5 py-1 text-[12px] disabled:cursor-not-allowed",
            value === o.value ? "bg-[var(--sd-ink)] text-[var(--sd-card)]" : "text-[var(--sd-muted)] hover:bg-[var(--sd-bg-soft)]",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function SettingInput({ idPrefix, field, value, onChange, disabled }: { idPrefix: string; field: SettingField; value: unknown; onChange: (v: unknown) => void; disabled?: boolean }) {
  const id = `set-${idPrefix}-${field.fieldname}`;
  if (field.fieldtype === "Check") {
    return (
      <label htmlFor={id} className="flex items-center gap-2 text-[13px] text-[var(--sd-ink)]">
        <Switch id={id} aria-label={field.label} checked={!!Number(value)} disabled={disabled} onCheckedChange={(c) => onChange(c ? 1 : 0)} />
        {field.label}
      </label>
    );
  }
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={id}>{field.label}</Label>
      {field.choices ? (
        <Picker
          id={id}
          label={field.label}
          value={String(value ?? "")}
          onChange={onChange}
          options={field.choices}
          clearable
          clearLabel={field.clear_label ?? "—"}
          placeholder={field.clear_label ?? undefined}
          disabled={disabled}
        />
      ) : field.fieldtype === "Select" ? (
        <Picker
          id={id}
          label={field.label}
          value={String(value ?? "")}
          onChange={onChange}
          options={selectOptions(field.options).values}
          clearable={selectOptions(field.options).clearable}
          disabled={disabled}
        />
      ) : (
        <Input
          id={id}
          value={value === null || value === undefined ? "" : String(value)}
          inputMode={NUMBER_TYPES.has(field.fieldtype) ? "decimal" : undefined}
          className={NUMBER_TYPES.has(field.fieldtype) ? "tabular-nums" : undefined}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
      {field.unit && <p className="text-[11.5px] text-[var(--sd-quiet)]">In {field.unit}</p>}
      {field.description && <p className="text-[11.5px] text-[var(--sd-quiet)]">{field.description}</p>}
    </div>
  );
}

export function TableEditor({ table, rows, onChange, disabled }: { table: SettingTable; rows: TableRow[]; onChange: (rows: TableRow[]) => void; disabled?: boolean }) {
  const set = (i: number, c: TableColumn, v: unknown) => onChange(rows.map((r, j) => (j === i ? { ...r, [c.fieldname]: v } : r)));
  return (
    <div className="flex min-w-0 flex-col gap-2" data-testid={`table-${table.fieldname}`}>
      <span className="text-[12.5px] font-medium text-[var(--sd-ink)]">{table.label}</span>
      {rows.length === 0 ? (
        <p className="text-[12.5px] text-[var(--sd-muted)]">No rows yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-[12.5px]">
            <thead>
              <tr className="text-left text-[11px] uppercase tracking-[0.08em] text-[var(--sd-quiet)]">
                {table.columns.map((c) => (
                  <th key={c.fieldname} className="py-1 pr-2 font-medium">{c.label}</th>
                ))}
                {!disabled && <th className="py-1"><span className="sr-only">Remove</span></th>}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}>
                  {table.columns.map((c) => (
                    <td key={c.fieldname} className="py-1 pr-2">
                      {c.fieldtype === "Check" ? (
                        <Switch aria-label={`${table.label} row ${i + 1} ${c.label}`} checked={!!Number(r[c.fieldname])} disabled={disabled} onCheckedChange={(v) => set(i, c, v ? 1 : 0)} />
                      ) : (
                        <Input
                          aria-label={`${table.label} row ${i + 1} ${c.label}`}
                          value={r[c.fieldname] === null || r[c.fieldname] === undefined ? "" : String(r[c.fieldname])}
                          inputMode={NUMBER_TYPES.has(c.fieldtype) ? "decimal" : undefined}
                          disabled={disabled}
                          className="h-8 min-w-[5rem]"
                          onChange={(e) => set(i, c, e.target.value)}
                        />
                      )}
                    </td>
                  ))}
                  {!disabled && (
                    <td className="py-1 text-right">
                      <Button variant="outline" size="sm" aria-label={`Remove ${table.label} row ${i + 1}`} onClick={() => onChange(rows.filter((_, j) => j !== i))}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!disabled && (
        <div>
          <Button variant="outline" size="sm" aria-label={`Add a row to ${table.label}`} onClick={() => onChange([...rows, Object.fromEntries(table.columns.map((c) => [c.fieldname, c.fieldtype === "Check" ? 0 : ""]))])}>
            <Plus className="h-3.5 w-3.5" /> Add row
          </Button>
        </div>
      )}
    </div>
  );
}
