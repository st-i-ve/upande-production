import type { ProtocolDiff as Diff, ProtocolRow } from "@/lib/protocols-api";

const LABEL: Record<string, string> = {
  operation: "Activity",
  week: "Week",
  later_cycle_week: "Week in later cycles",
  repeats: "Repeats",
  schedule: "Schedule",
  interval_weeks: "Interval (weeks)",
  times_per_week: "Times per week",
  establishment_period_weeks: "Establishment period (weeks)",
  pre_harvest_interval_days: "PHI (days)",
  occurrences: "Occurrences",
  later_cycle_timing: "Later cycles: 0 means 0",
  later_cycle_establishment_weeks: "Establishment in later cycles (weeks)",
  later_cycle_occurrences: "Occurrences in later cycles",
  planned_qty: "Planned qty",
  description: "Description",
  item: "Item",
  farm: "Farm",
  net_bed_m2: "Net bed area (m²)",
  plants_per_bed: "Plants per bed",
  lighting_hours_wet: "Lighting hours (wet season)",
  lighting_hours_dry: "Lighting hours (dry season)",
  lighting_window: "Lighting window",
  crop_height_lights_on_cm: "Crop height at lights on (cm)",
  crop_height_lights_off: "Crop height at lights off",
  harvest_split: "Harvest split (rows)",
};
const TABLE: Record<string, string> = {
  key_activities: "Key activities",
  cultural_activities: "Cultural activities",
};
const show = (v: unknown) => (v === null || v === undefined || v === "" ? "none" : String(v));

function rowLine(s?: ProtocolRow) {
  if (!s) return "";
  const r = s as unknown as Record<string, unknown>;
  const parts: string[] = [];
  if (r.week != null) {
    parts.push(`week ${r.week}${Number(r.week) < 1 ? " (before planting)" : ""}${r.repeats === "First cycle only" ? ", first cycle only" : ""}`);
    if (Number(r.later_cycle_week) > 0 && r.repeats !== "First cycle only") parts.push(`week ${r.later_cycle_week} in later cycles`);
  }
  if (r.schedule) {
    parts.push(r.schedule === "As needed" ? "as needed" : `every ${show(r.interval_weeks)} wk`);
    if (Number(r.times_per_week) > 1) parts.push(`${r.times_per_week}× / week`);
    if (r.establishment_period_weeks) parts.push(`from week ${r.establishment_period_weeks}`);
    if (r.pre_harvest_interval_days) parts.push(`PHI ${r.pre_harvest_interval_days} d`);
    // later-cycle values: 0 / empty = the first-cycle value, unless later_cycle_timing makes 0 count
    const exact = Number(r.later_cycle_timing) > 0;
    const est = Number(r.later_cycle_establishment_weeks) || 0;
    const occ = Number(r.later_cycle_occurrences) || 0;
    const later: string[] = [];
    if (est) later.push(`from week ${est}`);
    else if (exact) later.push("from the cutback");
    if (occ) later.push(`${occ} times`);
    else if (exact) later.push("until the cycle ends");
    if (later.length) parts.push(`later cycles: ${later.join(", ")}`);
  }
  if (r.planned_qty) parts.push(`qty ${r.planned_qty}`);
  if (r.description) parts.push(String(r.description));
  return parts.join(", ");
}

/** What changed in this version against the previous one. */
export function ProtocolDiff({ diff }: { diff: Diff }) {
  const none = diff.fields.length === 0 && diff.steps.length === 0;
  return (
    <div data-testid="protocol-diff" className="flex flex-col gap-1.5 text-[12.5px]">
      {!diff.previous && <p className="text-[var(--sd-muted)]">First version: every activity is new.</p>}
      {diff.previous && none && <p className="text-[var(--sd-muted)]">No differences from {diff.previous}.</p>}
      {diff.fields.map((f) => (
        <p key={f.field}>
          <span className="font-medium text-[var(--sd-ink)]">{LABEL[f.field] ?? f.field}</span>{" "}
          <span className="text-[var(--sd-muted)] line-through">{show(f.before)}</span> {"→"}{" "}
          <span className="font-medium text-[var(--sd-ink)]">{show(f.after)}</span>
        </p>
      ))}
      {diff.steps.map((s, i) => (
        <div key={i} data-testid={`diff-step-${s.change}`} className="rounded-[var(--sd-radius-lg)] bg-[var(--sd-bg-soft)] px-3 py-2">
          <p className="font-medium text-[var(--sd-ink)]">
            <span
              className={
                s.change === "added"
                  ? "text-[var(--sd-data-green)]"
                  : s.change === "removed"
                    ? "text-[var(--sd-data-red)]"
                    : "text-[var(--sd-data-amber)]"
              }
            >
              {s.change === "added" ? "Added" : s.change === "removed" ? "Removed" : "Changed"}
            </span>{" "}
            {s.operation_name}{" "}
            {s.table && <span data-testid="diff-table" className="text-[11.5px] font-normal text-[var(--sd-quiet)]">{TABLE[s.table] ?? s.table}</span>}
          </p>
          {s.change === "changed" ? (
            <ul className="mt-0.5 text-[var(--sd-muted)]">
              {s.changes?.map((c) => (
                <li key={c.field}>
                  {LABEL[c.field] ?? c.field}: <span className="line-through">{show(c.before)}</span> {"→"}{" "}
                  <span className="font-medium text-[var(--sd-ink)]">{show(c.after)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-[var(--sd-muted)]">{rowLine(s.change === "added" ? s.after : s.before)}</p>
          )}
        </div>
      ))}
    </div>
  );
}
