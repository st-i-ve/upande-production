import { useEffect, useState } from "react";
import { cropLabel } from "@/lib/field-crops";
import { KpiCard, KpiGrid } from "@/components/KpiCard";
import { RowsSkeleton } from "@/components/Loading";
import { useToast } from "@/components/Toast";
import { RunningCycles } from "@/components/blocks/RunningCycles";
import { SeasonTotalsTable } from "@/components/forecast/SeasonTotals";
import { BlockFigure, type Callout } from "@/components/BlockFigure";
import { StatusPill } from "@/components/blocks/StatusPill";
import { CostCentre } from "@/components/StatusKit";
import { Button } from "@/components/ui/button";
import { listVarieties } from "@/lib/varieties-api";
import { BODY_ROW, TD, TDR, TH, THEAD_ROW, THR } from "@/components/blocks/tableStyles";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { getUnit, harvestPatternLabel, type OverviewBlock, type Row, type Unit } from "@/lib/api";
import { isError } from "@/lib/frappe";
import { ha, kes, qty, shortDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { labourLabel } from "../../lib/labour-term";

const str = (v: unknown) => (v == null || v === "" ? "—" : String(v));

/** The drawing's pointers: the bed's area, its plants, the running cycle's stage, and its latest feeding
 *  (what a crop nutrition plug-in recorded) or else its latest plug-in activity. */
function unitCallouts(area: number, plants: number, usesCycles: boolean, data: Unit): Callout[] {
  const out: Callout[] = [
    { label: "Area", value: `${ha(area)} ha` },
    { label: "Plants", value: plants ? qty(plants) : "—" },
  ];
  const running = data.cycles.find((c) => c.status === "Active" || c.status === "Harvesting");
  out.push(
    usesCycles
      ? { label: "Stage", value: running ? running.current_stage || running.status : "No cycle running" }
      : { label: "Status", value: data.unit.status || "—" },
  );
  const acts = data.plugin_activity ?? [];
  // The latest done, not the next due: plug-ins list what is coming too, dated ahead.
  const today = new Date().toISOString().slice(0, 10);
  const feed = acts.find((a) => a.date <= today && /fertili[sz]|fertigat|feed/i.test(a.title) && !/\bdue\b/i.test(a.title)) ?? null;
  if (feed) out.push({ label: "Last feeding", value: `${feed.title}, ${shortDate(feed.date)}` });
  else out.push({ label: "Last feeding", value: "None recorded" });
  return out;
}

/** A side panel for one unit: its rotation history and its recent work. */
export function UnitDrawer({
  name,
  unitLabel,
  stats,
  uom,
  usesCycles = true,
  accent = "#3f7d3a",
  cropName,
  withCrops = false,
  onAddCycle,
  onClear,
  onSplit,
  onMerge,
  onRecordHarvest,
  onClose,
}: {
  name: string;
  unitLabel: string;
  /** Season totals for this unit from the overview, when they have arrived. */
  stats?: OverviewBlock;
  uom?: string;
  usesCycles?: boolean;
  accent?: string;
  /** With the crop's name, the cycle cards show the expected kg per year of each variety. */
  cropName?: string;
  /** The section has more than one crop: only then do cycles show their crop. */
  withCrops?: boolean;
  /** Shows an Add crop cycle button (sections that add cycles here). */
  onAddCycle?: () => void;
  /** Opens the Clear unit dialog. */
  onClear?: () => void;
  /** Opens the Split dialog (any unit type, any crop). */
  onSplit?: () => void;
  /** Opens the Merge dialog. */
  onMerge?: () => void;
  /** Opens the Record harvest dialog for this block (blocks with a running cycle). */
  onRecordHarvest?: () => void;
  onClose: () => void;
}) {
  const toast = useToast();
  const [data, setData] = useState<Unit | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [yields, setYields] = useState<Record<string, number>>({});

  useEffect(() => {
    if (!cropName || !usesCycles) return;
    let live = true;
    void listVarieties(cropName).then((r) => {
      if (!live || isError(r)) return;
      setYields(Object.fromEntries(r.varieties.filter((v) => v.expected_yield_per_plant).map((v) => [v.name, Number(v.expected_yield_per_plant)])));
    });
    return () => {
      live = false;
    };
  }, [cropName, usesCycles]);

  useEffect(() => {
    let live = true;
    setLoading(true);
    void getUnit(name).then((r) => {
      if (!live) return;
      setLoading(false);
      if (isError(r)) {
        setFailed(true);
        toast(r.error, "error");
        return;
      }
      setData(r as Unit);
    });
    return () => {
      live = false;
    };
  }, [name, toast]);

  const u = data?.unit;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        className="left-auto right-0 top-0 h-full max-h-none w-full max-w-[560px] grid-cols-[minmax(0,1fr)] translate-x-0 translate-y-0 content-start overflow-y-auto sm:rounded-none sm:rounded-l-[var(--sd-radius-card)]"
      >
        <DialogHeader>
          <DialogTitle className="text-[22px] tracking-tight">{name}</DialogTitle>
          <DialogDescription className="flex flex-wrap items-center gap-2">
            {u ? (
              <>
                <span>{u.parent ? `${u.unit_type} in ${u.parent}` : u.unit_type}</span>
                <StatusPill status={u.status} clearedOn={u.cleared_on as string | null | undefined} />
                {onRecordHarvest && (
                  <Button size="sm" onClick={onRecordHarvest}>
                    Record harvest
                  </Button>
                )}
                {onClear && (
                  <Button size="sm" variant="outline" onClick={onClear}>
                    Clear unit
                  </Button>
                )}
                {onSplit && u.status !== "Retired" && (
                  <Button size="sm" variant="outline" onClick={onSplit}>
                    Split
                  </Button>
                )}
                {onMerge && u.status !== "Retired" && (
                  <Button size="sm" variant="outline" onClick={onMerge}>
                    Merge
                  </Button>
                )}
              </>
            ) : (
              <span>{unitLabel}</span>
            )}
          </DialogDescription>
        </DialogHeader>

        {loading && !data ? (
          <RowsSkeleton rows={8} />
        ) : failed || !data || !u ? (
          <p className="text-[13px] text-[var(--sd-muted)]">This {unitLabel.toLowerCase()} could not be loaded.</p>
        ) : (
          <>
            <BlockFigure
              title={`${name} at a glance`}
              accent={accent}
              className="max-w-[480px]"
              callouts={unitCallouts(u.area_ha, u.plant_count, usesCycles, data)}
            />
            <KpiGrid cols={2}>
              <KpiCard label="Area" value={`${ha(u.area_ha)} ha`} hint={u.plant_count ? `${qty(u.plant_count)} plants` : undefined} />
              <KpiCard
                label="Plants per ha"
                value={u.plant_count && u.area_ha ? qty(u.plant_count / u.area_ha) : "—"}
              />
              {stats && <KpiCard label="Open tasks" value={qty(stats.tasks_open)} hint="this week" tone={stats.tasks_open ? "warning" : "good"} />}
              {stats && <KpiCard label="Harvest this season" value={`${qty(stats.harvest_qty_season)}${uom ? ` ${uom}` : ""}`} />}
              {stats && (
                <KpiCard
                  label="Person-days this season"
                  value={qty(stats.person_days_season)}
                  hint={stats.labour_paid_season != null ? `approved work · ${kes(stats.labour_paid_season)} paid by Work Management` : "approved work"}
                />
              )}
              <KpiCard
                label="Recent work"
                value={qty(data.recent_work.length)}
                hint="latest entries"
              />
            </KpiGrid>
            {!!u.derived_from && (
              <p data-testid="unit-derived-from" className="text-[12px] text-[var(--sd-muted)]">
                {String(u.derived_from)}
              </p>
            )}
            <p className="flex items-center gap-2 text-[12px] text-[var(--sd-quiet)]" data-testid="unit-cost-centre">
              Cost centre <CostCentre value={u.cost_center as string | null | undefined} className="text-[var(--sd-muted)]" />
            </p>

            {usesCycles && (
            <section className="flex flex-col gap-2">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[13px] font-semibold text-[var(--sd-ink)]">Running cycles</h3>
                {onAddCycle && (
                  <Button size="sm" onClick={onAddCycle}>
                    Add crop cycle
                  </Button>
                )}
              </div>
              {data.cycles.some((c) => c.status === "Active" || c.status === "Harvesting") ? (
                <RunningCycles withCrops={withCrops} cycles={data.cycles} blockArea={u.area_ha} blockTrees={u.plant_count} accent={accent} yieldPerTree={yields} />
              ) : (
                <p className="text-[13px] text-[var(--sd-muted)]">No cycle is running on this {unitLabel.toLowerCase()}.</p>
              )}
            </section>
            )}

            {usesCycles && (
            <section className="flex flex-col gap-2">
              <h3 className="text-[13px] font-semibold text-[var(--sd-ink)]">Rotation history</h3>
              {data.cycles.length === 0 ? (
                <p className="text-[13px] text-[var(--sd-muted)]">No cycles on this {unitLabel.toLowerCase()} yet.</p>
              ) : (
                <div className="overflow-auto">
                  <table className="w-full min-w-[460px] text-[13px]">
                    <thead>
                      <tr className={THEAD_ROW}>
                        <th className={TH}>Cycle</th>
                        <th className={TH}>Started</th>
                        <th className={TH}>Harvest window</th>
                        <th className={TH}>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.cycles.map((c) => (
                        <tr key={c.name} className={BODY_ROW}>
                          <td className={TD}>
                            <div className="font-medium text-[var(--sd-ink)]">{withCrops && c.field_crop ? cropLabel(c.field_crop, c.variety, null, c.sub_crop) : c.item || c.title || c.name}</div>
                            <div className="text-[11px] text-[var(--sd-quiet)]">{harvestPatternLabel(c.harvest_pattern)}</div>
                          </td>
                          <td className={cn(TD, "tabular-nums")}>{shortDate(c.start_date)}</td>
                          <td className={cn(TD, "tabular-nums text-[var(--sd-muted)]")}>
                            {c.expected_harvest_start
                              ? `${shortDate(c.expected_harvest_start)} – ${shortDate(c.expected_harvest_end)}`
                              : "—"}
                          </td>
                          <td className={TD}>
                            <StatusPill status={c.status} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
            )}

            {(data.season_totals?.rows.length ?? 0) > 0 && (
              <section className="flex flex-col gap-2" data-testid="unit-season-totals">
                <h3 className="text-[13px] font-semibold text-[var(--sd-ink)]">Season totals</h3>
                <p className="text-[12px] text-[var(--sd-quiet)]">
                  The recorded picks are what the numbers use; a typed total is kept beside them and used only for a
                  season with no picks.
                </p>
                <SeasonTotalsTable rows={data.season_totals!.rows} />
              </section>
            )}

            {(data.plugin_activity?.length ?? 0) > 0 && (
              <section className="flex flex-col gap-2">
                <h3 className="text-[13px] font-semibold text-[var(--sd-ink)]">From other apps</h3>
                <ul className="flex flex-col divide-y divide-[var(--sd-line)] text-[13px]">
                  {data.plugin_activity!.map((a, i) => (
                    <li key={`${a.date}-${i}`} className="flex items-baseline gap-3 py-1.5">
                      <span className="w-20 shrink-0 tabular-nums text-[var(--sd-muted)]">{shortDate(a.date)}</span>
                      <span className="min-w-0 flex-1">
                        {a.url ? (
                          <a className="font-medium text-[var(--sd-ink)] underline-offset-2 hover:underline" href={a.url}>{a.title}</a>
                        ) : (
                          <span className="font-medium text-[var(--sd-ink)]">{a.title}</span>
                        )}
                        {a.detail && <span className="ml-2 text-[var(--sd-muted)]">{a.detail}</span>}
                      </span>
                      {a.source && <span className="shrink-0 text-[11px] text-[var(--sd-quiet)]">{a.source}</span>}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            <section className="flex flex-col gap-2">
              <h3 className="text-[13px] font-semibold text-[var(--sd-ink)]">Recent work</h3>
              {data.recent_work.length === 0 ? (
                <p className="text-[13px] text-[var(--sd-muted)]">No work recorded here yet.</p>
              ) : (
                <div className="overflow-auto">
                  <table className="w-full min-w-[460px] text-[13px]">
                    <thead>
                      <tr className={THEAD_ROW}>
                        <th className={TH}>Date</th>
                        <th className={TH}>{labourLabel().singular}</th>
                        <th className={TH}>Operation</th>
                        <th className={THR}>Qty</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.recent_work.map((w: Row, i) => (
                        <tr key={str(w.name) + i} className={BODY_ROW}>
                          <td className={cn(TD, "tabular-nums")}>{shortDate(w.work_date as string)}</td>
                          <td className={TD}>{str(w.employee_name ?? w.employee)}</td>
                          <td className={TD}>{str(w.operation)}</td>
                          <td className={TDR}>
                            {qty(Number(w.qty ?? 0), 1)}
                            {w.uom ? <span className="ml-1 text-[11px] text-[var(--sd-quiet)]">{String(w.uom)}</span> : null}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
