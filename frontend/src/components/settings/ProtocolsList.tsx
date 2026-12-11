import { useEffect, useState } from "react";
import { ChevronRight, Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { Picker } from "@/components/ui/picker";
import { SendBackDialog } from "@/components/approvals/SendBackDialog";
import { qty } from "@/lib/format";
import type {
  CulturalActivity,
  FeedingRow,
  KeyActivity,
  ProtocolFamily,
  ProtocolTables,
  ProtocolVersion,
  VersionStatus,
} from "@/lib/protocols-api";
import { cn } from "@/lib/utils";

const CHIP: Record<VersionStatus, string> = {
  Draft: "bg-[var(--sd-bg-soft)] text-[var(--sd-muted)]",
  "Pending Approval": "bg-[color-mix(in_srgb,var(--sd-data-amber)_18%,transparent)] text-[var(--sd-data-amber)]",
  Active: "bg-[color-mix(in_srgb,var(--sd-data-green)_18%,transparent)] text-[var(--sd-data-green)]",
  Superseded: "bg-[var(--sd-bg-soft)] text-[var(--sd-quiet)]",
  Rejected: "bg-[color-mix(in_srgb,var(--sd-data-red)_16%,transparent)] text-[var(--sd-data-red)]",
  Retired: "bg-[var(--sd-bg-soft)] text-[var(--sd-muted)] line-through decoration-[var(--sd-quiet)]",
};

export function StatusChip({ status }: { status: VersionStatus }) {
  return (
    <span data-testid="status-chip" className={cn("rounded-full px-2 py-0.5 text-[11px] font-medium", CHIP[status])}>
      {status}
    </span>
  );
}

/** An operation as the protocol pickers see it. */
export interface OpOption {
  value: string;
  label: string;
  /** Field Operation `activity_type`. */
  type: string;
}

export interface ProtocolActions {
  newVersion: (v: ProtocolVersion) => void;
  submit: (v: ProtocolVersion) => void;
  approve: (v: ProtocolVersion) => void;
  sendBack: (v: ProtocolVersion, note: string) => void;
  retire: (v: ProtocolVersion, reason: string) => void;
  unretire: (v: ProtocolVersion) => void;
  saveDraft: (v: ProtocolVersion, tables: ProtocolTables) => void;
}

export const KEY_HINT = "List key activities in the order of their week. Week 1 is the planting week; 0 or less is before planting (bed making, mulch, poles).";
export const LATER_WEEK_HINT = "Week in later cycles (from cutback). Leave empty to use Week.";
export const LATER_CULTURAL_HINT = "In later cycles (from cutback). Leave empty to use the first-cycle value.";
/** Lowest key week: 12 weeks before planting. */
export const MIN_KEY_WEEK = -12;

const EMPTY_KEY: KeyActivity = { operation: null, week: null, later_cycle_week: null, repeats: "Every cycle", planned_qty: null, description: null };
const EMPTY_CULTURAL: CulturalActivity = {
  operation: null, schedule: "Interval", interval_weeks: null, times_per_week: 1, establishment_period_weeks: null,
  pre_harvest_interval_days: null, occurrences: null, later_cycle_timing: 0, later_cycle_establishment_weeks: null,
  later_cycle_occurrences: null, planned_qty: null, description: null,
};

type LaterField = "later_cycle_establishment_weeks" | "later_cycle_occurrences";
const FIRST: Record<LaterField, "establishment_period_weeks" | "occurrences"> = {
  later_cycle_establishment_weeks: "establishment_period_weeks",
  later_cycle_occurrences: "occurrences",
};

/**
 * A later-cycle field of a cultural row as shown; null (empty) = the first-cycle value. The server keeps 0 for
 * empty, so a 0 is shown (and counts) only on a row with `later_cycle_timing` ticked.
 */
export function laterValue(r: CulturalActivity, field: LaterField): number | null {
  const v = Number(r[field] ?? 0);
  return Number(r.later_cycle_timing) ? v : v || null;
}

/**
 * Set a later-cycle field of a cultural row. Typing 0 in either field ticks `later_cycle_timing` (so the 0 counts:
 * from the cutback week / until the cycle ends); the other field, if empty, then takes the first-cycle value so it
 * still means the same.
 */
export function patchLater(r: CulturalActivity, field: LaterField, v: number | null): Partial<CulturalActivity> {
  const other: LaterField = field === "later_cycle_establishment_weeks" ? "later_cycle_occurrences" : "later_cycle_establishment_weeks";
  const shown = laterValue(r, other);
  if (v === 0 || shown === 0) {
    return { later_cycle_timing: 1, [field]: v ?? Number(r[FIRST[field]] ?? 0), [other]: shown ?? Number(r[FIRST[other]] ?? 0) };
  }
  return { later_cycle_timing: 0, [field]: v, [other]: shown };
}

const REPEATS = ["Every cycle", "First cycle only"];
const SCHEDULES = ["Interval", "As needed"];

/** Indexes of key rows whose week is lower than the row before (the list must run in week order). */
export function outOfOrder(rows: KeyActivity[]): Set<number> {
  const bad = new Set<number>();
  let last = -Infinity;
  rows.forEach((r, i) => {
    if (r.week == null) return;
    if (r.week < last) bad.add(i);
    else last = r.week;
  });
  return bad;
}

const num = (v: string): number | null => (v === "" ? null : Number(v));
const TH = "py-1.5 pr-3 font-medium";
const TH_CLS = "text-left text-[11px] uppercase tracking-[0.1em] text-[var(--sd-quiet)]";

function Section({ title, hint, children, onAdd, count }: {
  title: string;
  hint?: string;
  children: React.ReactNode;
  onAdd?: () => void;
  count: number;
}) {
  return (
    <section aria-label={title} className="mb-3 last:mb-0">
      <div className="mb-1 flex items-center gap-2">
        <h4 className="text-[12.5px] font-semibold text-[var(--sd-ink)]">{title}</h4>
        <span className="text-[11.5px] tabular-nums text-[var(--sd-quiet)]">{count}</span>
        <span className="flex-1" />
        {onAdd && (
          <Button type="button" size="sm" variant="ghost" className="h-7 px-2 text-[12px]" aria-label={`Add row to ${title}`} onClick={onAdd}>
            <Plus className="h-3.5 w-3.5" /> Add row
          </Button>
        )}
      </div>
      {hint && <p className="mb-1 text-[11.5px] text-[var(--sd-muted)]">{hint}</p>}
      {children}
    </section>
  );
}

function OpCell({ value, options, label, editable, names, onChange }: {
  value: string | null;
  options: OpOption[];
  label: string;
  editable: boolean;
  names: Record<string, string>;
  onChange: (v: string) => void;
}) {
  if (!editable) return <span className="font-medium text-[var(--sd-ink)]">{(value && names[value]) || value || "—"}</span>;
  const opts = options.map((o) => ({ value: o.value, label: o.label }));
  if (value && !opts.some((o) => o.value === value)) opts.push({ value, label: names[value] ?? value });
  return <Picker label={label} className="h-8 min-w-[11rem]" value={value ?? ""} onChange={onChange} options={opts} placeholder="Activity" />;
}

function RemoveCell({ editable, label, onRemove }: { editable: boolean; label: string; onRemove: () => void }) {
  if (!editable) return null;
  return (
    <td className="py-1 text-right">
      <button type="button" aria-label={label} onClick={onRemove} className="rounded p-1 text-[var(--sd-quiet)] hover:text-[var(--sd-data-red)]">
        <X className="h-3.5 w-3.5" />
      </button>
    </td>
  );
}

function floweringPattern(v: ProtocolVersion): string | null {
  if (!v.is_flowering) return null;
  if (v.flowering_pattern === "Seasonal") {
    const seasons = (v.flowering_seasons ?? []).map((s) => `${s.season_name} (${s.start_month})`);
    return seasons.length ? seasons.join(", ") : "Seasonal";
  }
  if (v.flowering_pattern === "Interval" && v.flowering_interval_weeks) return `Every ${v.flowering_interval_weeks} weeks`;
  return null;
}

function Template({ v }: { v: ProtocolVersion }) {
  const items: [string, unknown][] = [
    ["Lifespan (years)", v.lifespan_years],
    ["Harvest pattern", v.harvest_pattern],
    ["Harvest interval (weeks)", v.harvest_interval_weeks],
    ["Weeks to first flowering", v.is_flowering ? v.weeks_to_first_flowering : null],
    ["Weeks flowering to harvest", v.is_flowering ? v.weeks_flowering_to_harvest : null],
    ["Weeks to maturity", v.weeks_to_maturity],
    ["Flowering pattern", floweringPattern(v)],
    ["Plants per m²", v.plants_per_m2],
    ["Growing cycle", v.growing_cycle_type],
    ["Weeks in ground", v.weeks_in_ground],
    ["Establishment (weeks)", v.establishment_weeks],
    ["Flushes", v.total_flushes],
    ["Stems per plant (life)", v.stems_per_plant_life],
    ["Stems per cut", v.stems_per_cut],
    ["Field losses %", v.field_losses_pct],
    ["Harvest weeks per year", v.harvest_weeks_per_year],
    ["Yield curve (stems per plant per flush)", (v.flushes ?? []).length ? (v.flushes ?? []).map((f) => f.stems_per_plant ?? "–").join(" · ") : null],
    ["Grade mix", (v.grade_mix ?? []).length ? (v.grade_mix ?? []).map((g) => `${g.grade} ${g.share_pct}%`).join(" · ") : null],
  ];
  const shown = items.filter(([, x]) => x !== null && x !== undefined && x !== "" && x !== 0);
  if (!shown.length) return null;
  return (
    <dl data-testid="protocol-template" className="mb-3 flex flex-wrap gap-x-5 gap-y-1.5 rounded-[var(--sd-radius-lg)] bg-[var(--sd-card)] px-3 py-2">
      {shown.map(([k, x]) => (
        <div key={k} className="flex flex-col">
          <dt className="text-[10.5px] uppercase tracking-[0.1em] text-[var(--sd-quiet)]">{k}</dt>
          <dd className="text-[12.5px] font-medium tabular-nums text-[var(--sd-ink)]">{String(x)}</dd>
        </div>
      ))}
    </dl>
  );
}

const weeks = (r: FeedingRow) => (r.week_from == null ? "" : r.week_to && r.week_to !== r.week_from ? `${r.week_from}–${r.week_to}` : String(r.week_from));

/** How the farm grows the variety: beds, lighting, harvest split and the feeding programme (read-only here). */
function Practice({ v }: { v: ProtocolVersion }) {
  const items: [string, unknown][] = [
    ["Farm", v.farm],
    ["Net bed area (m²)", v.net_bed_m2],
    ["Plants per bed", v.plants_per_bed],
    ["Lighting (wet season)", v.lighting_hours_wet ? `${v.lighting_hours_wet} h/night` : null],
    ["Lighting (dry season)", v.lighting_hours_dry ? `${v.lighting_hours_dry} h/night` : null],
    ["Lighting window", v.lighting_window],
    ["Height at lights on (cm)", v.crop_height_lights_on_cm],
    ["Lights off at", v.crop_height_lights_off],
    ["Harvest split", (v.harvest_split ?? []).length ? (v.harvest_split ?? []).map((h) => `wk ${h.week}: ${h.share_pct}%`).join(" · ") : null],
  ];
  const shown = items.filter(([, x]) => x !== null && x !== undefined && x !== "" && x !== 0);
  const feed = v.feeding_programme ?? [];
  if (!shown.length && !feed.length) return null;
  return (
    <div data-testid="protocol-practice" className="mb-3">
      {shown.length > 0 && (
        <dl className="mb-2 flex flex-wrap gap-x-5 gap-y-1.5 rounded-[var(--sd-radius-lg)] bg-[var(--sd-card)] px-3 py-2">
          {shown.map(([k, x]) => (
            <div key={k} className="flex flex-col">
              <dt className="text-[10.5px] uppercase tracking-[0.1em] text-[var(--sd-quiet)]">{k}</dt>
              <dd className="text-[12.5px] font-medium tabular-nums text-[var(--sd-ink)]">{String(x)}</dd>
            </div>
          ))}
        </dl>
      )}
      {feed.length > 0 && (
        <Section title="Feeding and irrigation programme" count={feed.length}>
          {v.feeding_source && (
            <p className="mb-1.5 text-[12px] text-[var(--sd-muted)]">
              From crop nutrition&apos;s fertigation programme{" "}
              <a className="font-medium text-[var(--sd-ink)] underline underline-offset-2" href={v.feeding_source.url}>{v.feeding_source.label}</a>, where it is edited.
            </p>
          )}
          <div className="overflow-x-auto">
            <table className="w-full min-w-[40rem] text-[12.5px]">
              <thead><tr className={TH_CLS}>
                <th className={TH}>Cycle</th><th className={TH}>Week</th><th className={TH}>Stage</th><th className={TH}>EC</th><th className={TH}>pH</th>
                <th className={TH}>Irrigation dry / wet</th><th className={TH}>Base feeding</th><th className={TH}>Foliar</th><th className={TH}>Drench / spray</th><th className={TH}>PHI (days)</th>
              </tr></thead>
              <tbody>
                {feed.map((r, i) => (
                  <tr key={i} className="border-t border-[var(--sd-line)] align-top">
                    <td className="py-1 pr-2">{r.cycle}</td>
                    <td className="py-1 pr-2 tabular-nums">{weeks(r) || "—"}</td>
                    <td className="py-1 pr-2">{r.stage || "—"}</td>
                    <td className="py-1 pr-2 tabular-nums">{r.ec ?? "—"}</td>
                    <td className="py-1 pr-2 tabular-nums">{r.ph ?? "—"}</td>
                    <td className="py-1 pr-2 tabular-nums">{r.irrigation_dry ?? "—"} / {r.irrigation_wet ?? "—"}{r.irrigation_unit ? ` ${r.irrigation_unit}` : ""}</td>
                    <td className="py-1 pr-2">{r.base_feeding || "—"}</td>
                    <td className="py-1 pr-2">{r.foliar || "—"}</td>
                    <td className="py-1 pr-2">{r.drench_spray || "—"}</td>
                    <td className="py-1 pr-2 tabular-nums">{r.pre_harvest_interval_days ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}
    </div>
  );
}

function Activities({ v, operations, editable, onSave }: {
  v: ProtocolVersion;
  operations: OpOption[];
  editable: boolean;
  onSave: (t: ProtocolTables) => void;
}) {
  const initial = (): ProtocolTables => ({
    key_activities: v.key_activities ?? [],
    cultural_activities: v.cultural_activities ?? [],
  });
  const [t, setT] = useState<ProtocolTables>(initial);
  const dirty = JSON.stringify(t) !== JSON.stringify(initial());
  const names = Object.fromEntries(operations.map((o) => [o.value, o.label]));
  const scheduled = operations.filter((o) => o.type !== "Capital");
  const bad = outOfOrder(t.key_activities);

  const patch = <K extends keyof ProtocolTables>(k: K, i: number, p: Partial<ProtocolTables[K][number]>) =>
    setT((x) => ({ ...x, [k]: (x[k] as object[]).map((r, j) => (j === i ? { ...r, ...p } : r)) }));
  const add = <K extends keyof ProtocolTables>(k: K, row: ProtocolTables[K][number]) =>
    setT((x) => ({ ...x, [k]: [...(x[k] as object[]), { ...row }] }));
  const remove = (k: keyof ProtocolTables, i: number) => setT((x) => ({ ...x, [k]: x[k].filter((_, j) => j !== i) as never }));
  const empty = (n: number, text: string) => (n === 0 ? <p className="text-[12px] text-[var(--sd-muted)]">{text}</p> : null);

  return (
    <div>
      <Template v={v} />
      <Practice v={v} />

      <Section title="Key activities" hint={KEY_HINT} count={t.key_activities.length} onAdd={editable ? () => add("key_activities", EMPTY_KEY) : undefined}>
        {empty(t.key_activities.length, "No key activities.")}
        {t.key_activities.length > 0 && (
          <table className="w-full min-w-[34rem] text-[12.5px]">
            <thead><tr className={TH_CLS}>
              <th className={TH}>Activity</th><th className={TH} title="Week from planting: 1 is the planting week; 0 or less is before planting">Week</th><th className={TH} title={LATER_WEEK_HINT}>Later cycles</th><th className={TH}>Repeats</th><th className={`${TH} text-right`}>Qty</th><th className={TH}>Description</th>{editable && <th />}
            </tr></thead>
            <tbody>
              {t.key_activities.map((r, i) => {
                const op = (r.operation && names[r.operation]) || r.operation || "—";
                const wrong = bad.has(i);
                return (
                  <tr key={i} data-testid={`key-row-${i}`} data-out-of-order={wrong ? "true" : undefined} className={cn(wrong && "bg-[var(--sd-alert-error)]")}>
                    <td className="py-1 pr-2"><OpCell value={r.operation} options={scheduled} label={`Key activity ${i + 1}`} editable={editable} names={names} onChange={(x) => patch("key_activities", i, { operation: x })} /></td>
                    <td className="py-1 pr-2">
                      {editable
                        ? <Input aria-label={`Week for ${op}`} aria-invalid={wrong || undefined} className={cn("h-8 w-16", wrong && "border-[var(--sd-data-red)] text-[var(--sd-data-red)]")} type="number" min={MIN_KEY_WEEK} value={r.week ?? ""} onChange={(e) => patch("key_activities", i, { week: num(e.target.value) })} />
                        : <span className="tabular-nums text-[var(--sd-muted)]">{r.week ?? "—"}</span>}
                    </td>
                    <td className="py-1 pr-2">
                      {r.repeats === "First cycle only"
                        ? <span className="text-[var(--sd-quiet)]" title="Not done in later cycles">—</span>
                        : editable
                          ? <Input aria-label={`Week in later cycles for ${op}`} title={LATER_WEEK_HINT} placeholder={r.week != null ? String(r.week) : ""} className="h-8 w-16" type="number" min="1" value={r.later_cycle_week || ""} onChange={(e) => patch("key_activities", i, { later_cycle_week: num(e.target.value) })} />
                          : <span className="tabular-nums text-[var(--sd-muted)]">{r.later_cycle_week || "same"}</span>}
                    </td>
                    <td className="py-1 pr-2">
                      {editable
                        ? <Picker label={`Repeats for ${op}`} className="h-8 w-36" value={r.repeats ?? "Every cycle"} onChange={(x) => patch("key_activities", i, { repeats: x as KeyActivity["repeats"] })} options={REPEATS} />
                        : <span className="text-[var(--sd-muted)]">{r.repeats}</span>}
                    </td>
                    <td className="py-1 pr-2 text-right">
                      {editable
                        ? <Input aria-label={`Planned qty for ${op}`} className="ml-auto h-8 w-20 text-right" type="number" value={r.planned_qty ?? ""} onChange={(e) => patch("key_activities", i, { planned_qty: num(e.target.value) })} />
                        : <span className="tabular-nums">{r.planned_qty ? qty(r.planned_qty, 1) : "—"}</span>}
                    </td>
                    <td className="py-1 pr-2">
                      {editable
                        ? <Input aria-label={`Description for ${op}`} className="h-8" value={r.description ?? ""} onChange={(e) => patch("key_activities", i, { description: e.target.value })} />
                        : <span className="text-[var(--sd-muted)]">{r.description || ""}</span>}
                    </td>
                    <RemoveCell editable={editable} label={`Remove key activity ${i + 1}`} onRemove={() => remove("key_activities", i)} />
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
        {bad.size > 0 && (
          <p role="alert" className="mt-1 text-[12px] text-[var(--sd-data-red)]">
            Some rows are out of week order. {KEY_HINT}
          </p>
        )}
      </Section>

      <Section title="Cultural activities" count={t.cultural_activities.length} onAdd={editable ? () => add("cultural_activities", EMPTY_CULTURAL) : undefined}>
        {empty(t.cultural_activities.length, "No cultural activities.")}
        {t.cultural_activities.length > 0 && (
          <table className="w-full min-w-[58rem] text-[12.5px]">
            <thead><tr className={TH_CLS}>
              <th className={TH}>Activity</th>
              <th className={TH}>Schedule</th>
              <th className={TH}>Interval (weeks)</th>
              <th className={TH} title="How many times the activity is done in each week it falls due">Per week</th>
              <th className={TH} title="weeks after planting / last harvest">Establishment period (weeks)</th>
              <th className={TH} title="days before harvest">Pre-harvest interval, PHI (days)</th>
              <th className={TH} title="number of weeks the activity falls due; leave empty to repeat until the cycle ends">Occurrences</th>
              <th className={TH} title={`Establishment period, weeks after cutback. ${LATER_CULTURAL_HINT}`}>Later cycles: establishment</th>
              <th className={TH} title={`Occurrences after cutback; 0 repeats until the cycle ends. ${LATER_CULTURAL_HINT}`}>Later cycles: occurrences</th>
              <th className={`${TH} text-right`}>Qty</th>
              <th className={TH}>Description</th>{editable && <th />}
            </tr></thead>
            <tbody>
              {t.cultural_activities.map((r, i) => {
                const op = (r.operation && names[r.operation]) || r.operation || "—";
                const asNeeded = r.schedule === "As needed";
                const numCell = (field: "interval_weeks" | "establishment_period_weeks" | "pre_harvest_interval_days" | "occurrences", label: string, off = false, blank = "—") =>
                  editable
                    ? <Input aria-label={`${label} for ${op}`} className="h-8 w-20" type="number" min="0" disabled={off} value={off ? "" : (r[field] ?? "")} onChange={(e) => patch("cultural_activities", i, { [field]: num(e.target.value) })} />
                    : <span className="tabular-nums text-[var(--sd-muted)]">{off ? "—" : (r[field] ?? blank)}</span>;
                return (
                  <tr key={i} data-testid={`cultural-row-${i}`}>
                    <td className="py-1 pr-2"><OpCell value={r.operation} options={scheduled} label={`Cultural activity ${i + 1}`} editable={editable} names={names} onChange={(x) => patch("cultural_activities", i, { operation: x })} /></td>
                    <td className="py-1 pr-2">
                      {editable
                        ? <Picker label={`Schedule for ${op}`} className="h-8 w-32" value={r.schedule ?? "Interval"} onChange={(x) => patch("cultural_activities", i, x === "As needed" ? { schedule: "As needed", interval_weeks: null } : { schedule: "Interval" })} options={SCHEDULES} />
                        : <span className="text-[var(--sd-muted)]">{r.schedule}</span>}
                    </td>
                    <td className="py-1 pr-2">{numCell("interval_weeks", "Interval weeks", asNeeded)}</td>
                    <td className="py-1 pr-2">
                      {editable
                        ? <Input aria-label={`Times per week for ${op}`} className="h-8 w-16" type="number" min="1" max="7" value={r.times_per_week ?? ""} onChange={(e) => patch("cultural_activities", i, { times_per_week: num(e.target.value) })} />
                        : <span className="tabular-nums text-[var(--sd-muted)]">{r.times_per_week ?? 1}× / week</span>}
                    </td>
                    <td className="py-1 pr-2">{numCell("establishment_period_weeks", "Establishment period weeks")}</td>
                    <td className="py-1 pr-2">{numCell("pre_harvest_interval_days", "PHI days")}</td>
                    <td className="py-1 pr-2">{numCell("occurrences", "Occurrences", asNeeded, "until cycle end")}</td>
                    {(["later_cycle_establishment_weeks", "later_cycle_occurrences"] as const).map((f) => {
                      const val = laterValue(r, f);
                      const lbl = f === "later_cycle_establishment_weeks" ? "Establishment weeks in later cycles" : "Occurrences in later cycles";
                      return (
                        <td key={f} className="py-1 pr-2">
                          {editable
                            ? <Input aria-label={`${lbl} for ${op}`} title={LATER_CULTURAL_HINT} placeholder="same" className="h-8 w-20" type="number" min="0" disabled={asNeeded} value={asNeeded || val == null ? "" : val} onChange={(e) => patch("cultural_activities", i, patchLater(r, f, num(e.target.value)))} />
                            : <span className="tabular-nums text-[var(--sd-muted)]">{asNeeded ? "—" : val == null ? "same" : f === "later_cycle_occurrences" && val === 0 ? "until cycle end" : val}</span>}
                        </td>
                      );
                    })}
                    <td className="py-1 pr-2 text-right">
                      {editable
                        ? <Input aria-label={`Planned qty for ${op}`} className="ml-auto h-8 w-20 text-right" type="number" value={r.planned_qty ?? ""} onChange={(e) => patch("cultural_activities", i, { planned_qty: num(e.target.value) })} />
                        : <span className="tabular-nums">{r.planned_qty ? qty(r.planned_qty, 1) : "—"}</span>}
                    </td>
                    <td className="py-1 pr-2">
                      {editable
                        ? <Input aria-label={`Description for ${op}`} className="h-8" value={r.description ?? ""} onChange={(e) => patch("cultural_activities", i, { description: e.target.value })} />
                        : <span className="text-[var(--sd-muted)]">{r.description || ""}</span>}
                    </td>
                    <RemoveCell editable={editable} label={`Remove cultural activity ${i + 1}`} onRemove={() => remove("cultural_activities", i)} />
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Section>

      {editable && (
        <div className="mt-2 flex justify-end">
          <Button type="button" size="sm" disabled={!dirty} onClick={() => onSave(t)}>Save draft</Button>
        </div>
      )}
    </div>
  );
}

/** Asks the manager why a protocol is being retired. The reason is required and kept on the version. */
function RetireDialog({ open, label, onCancel, onConfirm }: {
  open: boolean;
  label: string;
  onCancel: () => void;
  onConfirm: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  useEffect(() => {
    if (open) setReason("");
  }, [open]);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onCancel()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Retire {label}</DialogTitle>
          <DialogDescription>
            New cycles and work plans stop using it. Cycles already on it keep their history. You can un-retire it later.
          </DialogDescription>
        </DialogHeader>
        <Textarea aria-label="Reason for retiring" placeholder="Why is this protocol being retired?" value={reason}
          onChange={(e) => setReason(e.target.value)} rows={3} autoFocus />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
          <Button type="button" disabled={!reason.trim()} onClick={() => onConfirm(reason.trim())}>Retire</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function Version({ fam, v, operations, canPlan, canManage, actions }: {
  fam: ProtocolFamily;
  v: ProtocolVersion;
  operations: OpOption[];
  canPlan: boolean;
  canManage: boolean;
  actions: ProtocolActions;
}) {
  const [asking, setAsking] = useState(false);
  const [retiring, setRetiring] = useState(false);
  const label = `${fam.label} v${v.version}`;
  const inProgress = fam.versions.some((x) => x.version_status === "Draft" || x.version_status === "Pending Approval");
  return (
    <div data-testid={`version-${v.name}`} className="rounded-[var(--sd-radius-lg)] bg-[var(--sd-bg-soft)] px-4 py-3 shadow-[var(--sd-shadow-inset)]">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <span className="text-[13px] font-medium text-[var(--sd-ink)]">Version {v.version}</span>
        <StatusChip status={v.version_status} />
        <span className="flex-1" />
        {v.version_status === "Active" && canPlan && !fam.has_pending && !fam.versions.some((x) => x.version_status === "Draft") && (
          <Button type="button" size="sm" variant="ghost" aria-label={`New version of ${fam.label}`} onClick={() => actions.newVersion(v)}>New version</Button>
        )}
        {v.version_status === "Active" && canManage && !inProgress && (
          <Button type="button" size="sm" variant="ghost" aria-label={`Retire ${label}`} onClick={() => setRetiring(true)}>Retire</Button>
        )}
        {v.version_status === "Retired" && canManage && !fam.active && (
          <Button type="button" size="sm" variant="ghost" aria-label={`Un-retire ${label}`} onClick={() => actions.unretire(v)}>Un-retire</Button>
        )}
        {v.version_status === "Draft" && canPlan && (
          <Button type="button" size="sm" aria-label={`Submit ${label} for approval`} onClick={() => actions.submit(v)}>Submit for approval</Button>
        )}
        {v.version_status === "Pending Approval" && canManage && (
          <>
            <Button type="button" size="sm" variant="ghost" aria-label={`Send back ${label}`} onClick={() => setAsking(true)}>Send back</Button>
            <Button type="button" size="sm" aria-label={`Approve ${label}`} onClick={() => actions.approve(v)}>Approve</Button>
          </>
        )}
      </div>
      {v.review_note && v.version_status === "Draft" && (
        <p className="mb-2 rounded-[var(--sd-radius-lg)] bg-[var(--sd-card)] px-3 py-2 text-[12.5px] text-[var(--sd-ink)]">
          <span className="font-medium">Sent back:</span> {v.review_note}
        </p>
      )}
      {v.version_status === "Retired" && v.retire_reason && (
        <p data-testid="retire-reason" className="mb-2 rounded-[var(--sd-radius-lg)] bg-[var(--sd-card)] px-3 py-2 text-[12.5px] text-[var(--sd-ink)]">
          <span className="font-medium">Retired:</span> {v.retire_reason}
        </p>
      )}
      <Activities key={tablesKey(v)} v={v} operations={operations} editable={v.version_status === "Draft" && canPlan} onSave={(t) => actions.saveDraft(v, t)} />
      <SendBackDialog open={asking} cards={1} busy={false} onCancel={() => setAsking(false)} onConfirm={(n) => { setAsking(false); actions.sendBack(v, n); }} />
      <RetireDialog open={retiring} label={label} onCancel={() => setRetiring(false)} onConfirm={(r) => { setRetiring(false); actions.retire(v, r); }} />
    </div>
  );
}

const tablesKey = (v: ProtocolVersion) => JSON.stringify([v.key_activities, v.cultural_activities]);
const activityCount = (v: ProtocolVersion) =>
  (v.key_activities?.length ?? 0) + (v.cultural_activities?.length ?? 0);

/** Protocol families, each opening to its versions (status chips, steps, actions). Edit only on Drafts. */
export function ProtocolsList({ families, operations, canPlan, canManage, actions, openFamily, cropOf }: {
  families: ProtocolFamily[];
  operations: OpOption[];
  canPlan: boolean;
  canManage: boolean;
  actions: ProtocolActions;
  /** A family to open (e.g. one just created); its Draft shows in edit mode. */
  openFamily?: string | null;
  /** Sections with named crops: the crop a protocol is for (Cabbage), shown beside its name. */
  cropOf?: (f: ProtocolFamily) => string | null;
}) {
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => {
    if (openFamily) setOpen(openFamily);
  }, [openFamily]);
  if (!families.length) {
    return <p className="px-1 py-6 text-center text-[13px] text-[var(--sd-muted)]">No protocols defined for this crop yet.</p>;
  }
  return (
    <ul className="flex flex-col gap-1">
      {families.map((f) => {
        const expanded = open === f.family;
        const shown = f.versions.find((v) => v.version_status === "Active") ?? f.versions[0];
        return (
          <li key={f.family}>
            <button
              type="button"
              aria-expanded={expanded}
              onClick={() => setOpen(expanded ? null : f.family)}
              className="flex w-full items-center gap-3 rounded-[var(--sd-radius-lg)] px-3 py-2.5 text-left transition-all hover:bg-[var(--sd-bg-soft)]"
            >
              <ChevronRight className={cn("h-4 w-4 shrink-0 text-[var(--sd-quiet)] transition-transform", expanded && "rotate-90")} />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-[13px] font-medium text-[var(--sd-ink)]">
                  {f.label}
                  {cropOf?.(f) && <span data-testid="protocol-crop" className="ml-2 rounded-full bg-[var(--sd-bg-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--sd-muted)]">{cropOf(f)}</span>}
                </span>
                {f.item ? <span className="text-[11.5px] text-[var(--sd-muted)]">{f.item}</span> : null}
              </span>
              <span className="flex shrink-0 items-center gap-2">
                {f.versions.filter((v) => v.version_status !== "Active" && v.version_status !== "Superseded").map((v) => (
                  <StatusChip key={v.name} status={v.version_status} />
                ))}
                <span className="text-[11.5px] tabular-nums text-[var(--sd-quiet)]">
                  v{shown.version} · {activityCount(shown)} {activityCount(shown) === 1 ? "activity" : "activities"}
                </span>
              </span>
            </button>
            {expanded && (
              <div className="mb-1 ml-7 flex flex-col gap-2 overflow-x-auto">
                {f.versions.map((v) => (
                  <Version key={v.name} fam={f} v={v} operations={operations} canPlan={canPlan} canManage={canManage} actions={actions} />
                ))}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}
