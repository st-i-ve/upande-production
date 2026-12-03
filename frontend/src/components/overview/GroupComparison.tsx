import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { OverviewBlock } from "@/lib/api";
import { ha, qty } from "@/lib/format";
import { hasPrimary } from "@/lib/unit-words";
import { cn } from "@/lib/utils";

/**
 * The parent units (sections, greenhouses...) side by side, per hectare.
 *
 * The block table lists every unit's season totals, but a big section always
 * out-harvests a small one; per hectare is the comparison a manager is after,
 * and a table of totals hides it. One measure at a time on one axis (harvest
 * or person-days per ha, switched), sorted so the order is the reading.
 */

interface GroupRow {
  group: string;
  area: number;
  units: number;
  harvest: number;
  personDays: number;
  harvestHa: number;
  personDaysHa: number;
}

const AXIS = { fontSize: 11, fill: "var(--sd-quiet)" };
/** Whether there is anything to compare: some group harvested or had approved work. */
export function hasGroupFigures(rows: GroupRow[]): boolean {
  return rows.length > 1 && rows.some((g) => g.harvest > 0 || g.personDays > 0);
}

export function groupRows(blocks: OverviewBlock[]): GroupRow[] {
  const parents = new Set(blocks.map((b) => b.parent).filter(Boolean));
  // With a primary unit type the primary units are compared (their figures already sum their beds or rows);
  // without one, the leaves: the units that hold the work, not a group that already sums them.
  const primary = hasPrimary(blocks);
  const by = new Map<string, GroupRow>();
  for (const b of blocks) {
    if (!b.parent || (primary ? !Number(b.is_primary ?? 0) : parents.has(b.unit))) continue;
    const g = by.get(b.parent) ?? { group: b.parent, area: 0, units: 0, harvest: 0, personDays: 0, harvestHa: 0, personDaysHa: 0 };
    g.area += b.area_ha || 0;
    g.units += 1;
    g.harvest += b.harvest_qty_season || 0;
    g.personDays += b.person_days_season || 0;
    by.set(b.parent, g);
  }
  return [...by.values()]
    .filter((g) => g.area > 0)
    .map((g) => ({ ...g, harvestHa: g.harvest / g.area, personDaysHa: g.personDays / g.area }));
}

export function GroupComparison({
  blocks, groupLabel, uom, color,
}: { blocks: OverviewBlock[]; groupLabel: string; uom: string; color: string }) {
  const rows = useMemo(() => groupRows(blocks), [blocks]);
  const [measure, setMeasure] = useState<"harvest" | "labour">(() => (rows.some((g) => g.harvest > 0) ? "harvest" : "labour"));
  const [asTable, setAsTable] = useState(false);
  const key = measure === "harvest" ? "harvestHa" : "personDaysHa";
  const sorted = useMemo(() => [...rows].sort((a, b) => b[key] - a[key]), [rows, key]);
  const fmt = (v: number) => (measure === "harvest" ? `${qty(v)} ${uom}/ha` : `${qty(v, 1)} person-days/ha`);
  const height = Math.max(120, sorted.length * 34 + 24);
  const options = ["harvest", "labour"] as const;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {options.length > 1 ? (
          <div role="radiogroup" aria-label="Measure" className="inline-flex rounded-full bg-[var(--sd-bg-soft)] p-0.5 text-[12px]">
            {options.map((m) => (
              <button key={m} type="button" role="radio" aria-checked={measure === m} onClick={() => setMeasure(m)}
                className={cn("rounded-full px-3 py-1 font-medium transition-colors",
                  measure === m ? "bg-[var(--sd-card)] text-[var(--sd-ink)] shadow-[var(--sd-shadow-1)]" : "text-[var(--sd-muted)] hover:text-[var(--sd-ink)]")}>
                {m === "harvest" ? "Harvest per ha" : "Person-days per ha"}
              </button>
            ))}
          </div>
        ) : <span className="text-[12px] text-[var(--sd-muted)]">Harvest per ha</span>}
        <button type="button" onClick={() => setAsTable((t) => !t)} aria-pressed={asTable}
          className="text-[12px] font-medium text-[var(--sd-muted)] underline-offset-2 hover:text-[var(--sd-ink)] hover:underline">
          {asTable ? "Show as chart" : "Show as table"}
        </button>
      </div>

      {!sorted.some((g) => g[key] > 0) ? (
        <p className="py-3 text-[13px] text-[var(--sd-muted)]">{measure === "harvest" ? "No harvest recorded this season yet." : "No work approved this season yet."}</p>
      ) : asTable ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[26rem] text-[12.5px]" data-testid="group-comparison-table">
            <thead>
              <tr className="text-left text-[11px] text-[var(--sd-quiet)]">
                <th className="py-1.5 pr-3 font-medium">{groupLabel}</th>
                <th className="py-1.5 pr-3 text-right font-medium">Area</th>
                <th className="py-1.5 pr-3 text-right font-medium">Harvest</th>
                <th className="py-1.5 pr-3 text-right font-medium">Per ha</th>
                <th className="py-1.5 pr-3 text-right font-medium">Person-days per ha</th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((g) => (
                <tr key={g.group} className="border-t border-[var(--sd-line-soft)]">
                  <td className="py-1.5 pr-3 font-medium text-[var(--sd-ink)]">{g.group}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{ha(g.area)} ha</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{qty(g.harvest)} {uom}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{qty(g.harvestHa)}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{qty(g.personDaysHa, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ height }} className="w-full" role="img"
          aria-label={`${measure === "harvest" ? "Harvest" : "Person-days"} per hectare by ${groupLabel.toLowerCase()}: ${sorted.map((g) => `${g.group} ${fmt(g[key])}`).join(", ")}`}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={sorted} layout="vertical" margin={{ top: 0, right: 72, left: 0, bottom: 0 }} barCategoryGap={8}>
              <CartesianGrid horizontal={false} stroke="var(--sd-line-soft)" />
              <XAxis type="number" tick={AXIS} axisLine={false} tickLine={false} tickFormatter={(v: number) => qty(v)} />
              <YAxis type="category" dataKey="group" tick={AXIS} axisLine={false} tickLine={false} width={96} />
              <Tooltip
                cursor={{ fill: "var(--sd-bg-soft)" }}
                content={({ active, payload }) => {
                  const g = active ? (payload?.[0]?.payload as GroupRow | undefined) : undefined;
                  if (!g) return null;
                  return (
                    <div className="rounded-xl bg-[var(--sd-card)] px-3 py-2 text-[12px] shadow-[var(--sd-shadow-2)]">
                      <div className="font-semibold text-[var(--sd-ink)]">{g.group}</div>
                      <div className="text-[var(--sd-muted)]">{fmt(g[key])}</div>
                      <div className="text-[var(--sd-quiet)]">{qty(g.units)} units · {ha(g.area)} ha</div>
                    </div>
                  );
                }}
              />
              <Bar dataKey={key} fill={color} radius={[0, 4, 4, 0]} maxBarSize={22} isAnimationActive={false}>
                <LabelList dataKey={key} position="right" formatter={(v: number) => qty(v)} style={{ fontSize: 11, fill: "var(--sd-muted)" }} />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
