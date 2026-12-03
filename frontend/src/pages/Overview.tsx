import { GroupRollup } from "@/components/forecast/GroupRollup";
import { useCallback, useEffect, useMemo, useState } from "react";
import { FilterSelect } from "@/components/FilterSelect";
import { flagCurrentWeek } from "@/components/Sparkline";
import { KpiCard, KpiGrid } from "@/components/KpiCard";
import { cropTotalsText, hasFieldCrops } from "@/lib/field-crops";
import { RowsSkeleton, firstLoad } from "@/components/Loading";
import { PageShell } from "@/components/PageShell";
import { RefreshButton } from "@/components/RefreshButton";
import { SearchInput } from "@/components/SearchInput";
import { useToast } from "@/components/Toast";
import { BlockTable } from "@/components/overview/BlockTable";
import { EmptyNote, Panel } from "@/components/overview/Panel";
import { GroupComparison, groupRows, hasGroupFigures } from "@/components/overview/GroupComparison";
import { LeafEmpty } from "@/components/LeafArt";
import {
  DeviationList,
  ForecastChart,
  HarvestTrend,
  OperationsProgress,
  UpcomingList,
} from "@/components/overview/Panels";
import { cycleFlags, getOverview, type CycleFlagRow, type Overview as OverviewData } from "@/lib/api";
import { cropUsesCycles, pluralise, useCurrentCrop, viewLabel } from "@/lib/crops";
import { unitPlural } from "@/lib/unit-words";
import { isError } from "@/lib/frappe";
import { kes, qty } from "@/lib/format";
import { getOverviewExtras, type BlockExtra, type OverviewExtras } from "@/lib/overview-api";
import { routeHash } from "@/lib/router";
import { useCropScope } from "@/lib/crop-scope";
import { byScope } from "@/lib/scope-filter";
import { matchesQuery } from "@/lib/utils";
import { labourWords } from "../lib/labour-term";

/** The crop at a glance: this week's work, the season's harvest, the next
 *  four weeks of forecast, and where each unit stands. */
export function Overview() {
  const crop = useCurrentCrop();
  // The crop switcher: one crop's blocks and harvest, or all (null). The tiles and panels from the server stay section-wide.
  const { fieldCrop: scope, current: scopedCrop } = useCropScope();
  const toast = useToast();
  const accent = crop.accent_color || "#3f7d3a";
  const [data, setData] = useState<OverviewData | null>(null);
  const [extras, setExtras] = useState<OverviewExtras | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingExtras, setLoadingExtras] = useState(true);
  const [failed, setFailed] = useState(false);
  const [offProtocol, setOffProtocol] = useState<CycleFlagRow[] | null>(null);
  const [query, setQuery] = useState("");
  const [parent, setParent] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setLoadingExtras(true);
    // The extras are garnish: a failure there never blocks the page.
    void getOverviewExtras(crop.name).then((r) => {
      setLoadingExtras(false);
      if (!isError(r)) setExtras(r as OverviewExtras);
    });
    // Manager flags are garnish too: a failure leaves the card out.
    if (cropUsesCycles(crop)) {
      void cycleFlags(crop.name).then((f) => {
        if (f && !isError(f)) setOffProtocol((f as { rows: CycleFlagRow[] }).rows);
      });
    }
    const r = await getOverview(crop.name);
    setLoading(false);
    if (isError(r)) {
      setFailed(true);
      toast(r.error, "error");
      return;
    }
    setFailed(false);
    setData(r as OverviewData);
  }, [crop, toast]);

  useEffect(() => {
    setData(null);
    setExtras(null);
    setOffProtocol(null);
    void load();
  }, [load]);

  const waiting = firstLoad(loading, !!data);
  const exLoading = firstLoad(loadingExtras, !!extras);
  const t = data?.tiles;
  const units = unitPlural(crop).toLowerCase();
  const uom = crop.yield_uom;
  const usesCycles = cropUsesCycles(crop);
  const withCrops = hasFieldCrops(crop);
  const byCrop = useMemo(() => byScope(data?.harvest_by_crop ?? [], scope), [data, scope]);
  const blocks = useMemo(() => byScope(data?.blocks ?? [], scope), [data, scope]);

  const trend = extras?.trend;
  const series = (pick: (w: NonNullable<typeof trend>[number]) => number) =>
    flagCurrentWeek(trend?.map((w) => ({ week: w.week, value: pick(w) })));
  const fw = extras?.forecast_weeks;
  const pending = extras?.pending_approvals;

  const extraByUnit = useMemo(() => new Map<string, BlockExtra>((extras?.blocks ?? []).map((b) => [b.unit, b])), [extras]);
  const parents = useMemo(
    () => [...new Set(blocks.map((b) => b.parent).filter((p): p is string => !!p))].sort(),
    [blocks],
  );
  const groups = useMemo(() => groupRows(blocks), [blocks]);
  const shown = useMemo(
    () =>
      blocks.filter(
        (b) =>
          (!parent || b.parent === parent) &&
          matchesQuery(`${b.unit} ${b.parent ?? ""} ${b.item ?? ""} ${usesCycles ? b.cycle ?? "" : ""}`, query),
      ),
    [blocks, parent, query, usesCycles],
  );

  return (
    <PageShell
      title={viewLabel("overview", crop)}
      eyebrow={crop.name}
      actions={<RefreshButton onClick={load} loading={loading} label="the overview" />}
      description={`How the season stands: this week's work, harvest so far, and where each ${crop.unit_label.toLowerCase()} is.`}
    >
      <KpiGrid cols={3}>
        <KpiCard
          label="Week done"
          value={t ? `${qty(t.done_pct)}%` : "—"}
          hint={t ? `${qty(t.tasks_done)} of ${qty(t.tasks_total)} tasks` : undefined}
          series={series((w) => w.done_pct)}
          goodDirection="up"
          loading={waiting}
        />
        <KpiCard
          label="Deviations"
          value={t ? qty(t.deviations) : "—"}
          hint="late, partial, skipped or missed · last 4 weeks"
          tone={t && t.deviations > 0 ? "warning" : "default"}
          series={series((w) => w.deviations)}
          goodDirection="down"
          loading={waiting}
        />
        <KpiCard
          label="Person-days this month"
          value={t ? qty(t.person_days_mtd) : "—"}
          hint={
            t?.labour_paid_mtd != null
              ? `${labourWords().singular} work approved, month to date · ${kes(t.labour_paid_mtd)} paid by Work Management`
              : `${labourWords().singular} work approved, month to date`
          }
          series={trend?.length ? series((w) => w.person_days ?? 0) : undefined}
          loading={waiting}
        />
        <KpiCard
          label="Harvest this season"
          value={t ? (withCrops ? cropTotalsText(byCrop, qty) || "—" : `${qty(t.harvest_qty_season)} ${uom}`) : "—"}
          hint={withCrops ? "current calendar year, by crop" : "current calendar year"}
          series={withCrops ? undefined : series((w) => w.harvest)}
          goodDirection="up"
          loading={waiting}
        />
        <KpiCard
          label="Next 4 weeks"
          value={t ? (withCrops ? "By crop" : `${qty(t.forecast_next4)} ${uom}`) : "—"}
          hint={withCrops ? "pieces and kg are not added; see Forecast" : t ? `forecast, ${qty(t.committed_next4)} committed` : undefined}
          series={withCrops ? undefined : fw?.map((w) => ({ week: w.week, value: w.forecast }))}
          showDelta={false}
          loading={waiting}
        />
        <KpiCard
          label="Pending approvals"
          value={pending != null ? qty(pending) : "—"}
          hint={pending ? "submissions waiting for a manager" : "nothing waiting"}
          tone={pending ? "warning" : "accent"}
          href={routeHash(crop.crop_key, "approvals")}
          loading={exLoading}
        />
      </KpiGrid>

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Panel title="This week by operation" hint="Approved work, with work awaiting approval hatched.">
          <OperationsProgress rows={extras?.operations} color={accent} loading={exLoading} />
        </Panel>
        {withCrops ? (
          <Panel title="Harvest by crop" hint="This season, each crop in its own unit." className="lg:col-span-2">
            {waiting ? (
              <RowsSkeleton rows={3} />
            ) : byCrop.length === 0 ? (
              <EmptyNote>No harvest recorded this season.</EmptyNote>
            ) : (
              <ul className="divide-y divide-[var(--sd-line-soft)]" data-testid="harvest-by-crop">
                {byCrop.map((r) => (
                  <li key={`${r.field_crop}-${r.uom}`} className="flex items-center gap-3 py-2.5 text-[13px]">
                    <span className="h-2.5 w-2.5 rounded-full" style={{ background: (r.field_crop && data?.field_crops?.[r.field_crop]?.color) || accent }} />
                    <span className="flex-1 font-medium text-[var(--sd-ink)]">{r.field_crop ?? "Other"}</span>
                    <span className="tabular-nums text-[var(--sd-ink)]">{qty(r.qty)} {r.uom}</span>
                  </li>
                ))}
              </ul>
            )}
            {!waiting && byCrop.length > 0 && <GroupRollup rows={byCrop} crops={crop.field_crops} label="By crop group" />}
          </Panel>
        ) : (
          <>
            <Panel title="Harvest by week" hint={`Last 8 weeks, ${uom}.`}>
              <HarvestTrend trend={trend} color={accent} uom={uom} loading={exLoading} />
            </Panel>
            <Panel title="Forecast vs committed" hint={`Next four weeks, ${uom}.`}>
              <ForecastChart weeks={fw} color={accent} uom={uom} loading={exLoading} />
            </Panel>
          </>
        )}
        {!withCrops && hasGroupFigures(groups) && (
          <Panel
            title={`By ${(crop.parent_unit_label || "section").toLowerCase()}`}
            hint={`This season per hectare, so a small ${(crop.parent_unit_label || "section").toLowerCase()} compares fairly with a big one.`}
          >
            <GroupComparison blocks={blocks} groupLabel={crop.parent_unit_label || "Section"} uom={uom} color={accent} />
          </Panel>
        )}
        <Panel title="Upcoming tasks" hint="Open work due soonest.">
          <UpcomingList rows={extras?.upcoming} loading={exLoading} />
        </Panel>
        <Panel title="Recent deviations" hint="Last four weeks." className="lg:col-span-2">
          <DeviationList rows={extras?.recent_deviations} loading={exLoading} />
        </Panel>
        {offProtocol && (
          <Panel title="Off protocol" hint="Cycles that flowered or were picked later than expected, or have no date recorded." className="lg:col-span-2">
            {offProtocol.length === 0 ? (
              <EmptyNote>Every cycle is on protocol.</EmptyNote>
            ) : (
              <ul className="divide-y divide-[var(--sd-line-soft)]" data-testid="off-protocol">
                {offProtocol.map((r) => (
                  <li key={r.cycle} className="flex flex-wrap items-start gap-x-3 gap-y-1 py-2.5 text-[13px]">
                    <span className="w-40 shrink-0">
                      <span className="block font-medium text-[var(--sd-ink)]">{r.unit}</span>
                      <span className="block text-[11.5px] text-[var(--sd-quiet)]">{[r.variety, r.cycle].filter(Boolean).join(" · ")}</span>
                    </span>
                    <span className="min-w-0 flex-1 text-[var(--sd-sev-high)]">
                      {r.flags.map((f) => (
                        <span key={f} className="block break-words">{f}</span>
                      ))}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        )}
      </div>

      <Panel
        className="mt-4"
        title={unitPlural(crop)}
        hint={`${usesCycles ? "Current cycle, stage, open tasks" : "Open tasks"}, crew and season totals for each ${crop.unit_label.toLowerCase()}.`}
        tools={
          <div className="flex flex-wrap items-center gap-2">
            {parents.length > 1 && (
              <FilterSelect
                label={crop.parent_unit_label || "Parent"}
                value={parent}
                onChange={setParent}
                options={parents}
                allLabel={`All ${pluralise(crop.parent_unit_label || "parent").toLowerCase()}`}
              />
            )}
            <SearchInput size="md" value={query} onChange={setQuery} placeholder={`Search ${units}`} className="w-52" />
          </div>
        }
      >
        {waiting ? (
          <RowsSkeleton rows={6} />
        ) : failed && !data ? (
          <EmptyNote>The overview could not be loaded. Use the refresh button to try again.</EmptyNote>
        ) : data && scope && data.blocks.length > 0 && blocks.length === 0 ? (
          <EmptyNote>No {units} are growing {scopedCrop?.crop_name || scope} now.</EmptyNote>
        ) : data && blocks.length === 0 ? (
          <LeafEmpty title={`No ${units} recorded for ${crop.name} yet.`}>
            Once a {crop.unit_label.toLowerCase()} is recorded, with its area and plants, the season's work and harvest show here.
          </LeafEmpty>
        ) : (
          data && (
            <BlockTable
              blocks={shown}
              extras={extraByUnit}
              uom={uom}
              cropUnits={withCrops ? data.field_crops : undefined}
              unitLabel={crop.unit_label}
              usesCycles={usesCycles}
            />
          )
        )}
      </Panel>
    </PageShell>
  );
}
