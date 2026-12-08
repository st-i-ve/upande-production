import { useCallback, useEffect, useMemo, useState } from "react";
import { ChartSkeleton, RowsSkeleton, firstLoad } from "@/components/Loading";
import { ClearFiltersPill } from "@/components/ClearFiltersPill";
import { DateRangePicker, type DateRange } from "@/components/DateRangePicker";
import { flagCurrentWeek } from "@/components/Sparkline";
import { KpiCard } from "@/components/KpiCard";
import { PageShell } from "@/components/PageShell";
import { RefreshButton } from "@/components/RefreshButton";
import { SearchInput } from "@/components/SearchInput";
import { TogglePill } from "@/components/TogglePill";
import { useToast } from "@/components/Toast";
import { AccuracyTable, errorLimits, errorTone, vsForecast } from "@/components/forecast/AccuracyTable";
import { CommitmentsPanel } from "@/components/forecast/CommitmentsPanel";
import { FORECAST_CHART_HEIGHT, ForecastChart } from "@/components/forecast/ForecastChart";
import { CropTotals } from "@/components/forecast/CropTotals";
import { SamplesPanel } from "@/components/forecast/SamplesPanel";
import { SEASONS_CHART_HEIGHT, SeasonsChart } from "@/components/forecast/SeasonsChart";
import { Card, CardContent, CardDescription, CardHeaderRow, CardHeading, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { forecastSummary, listUnits, type ForecastSummary, type ForecastTotals } from "@/lib/api";
import { FilterSelect } from "@/components/FilterSelect";
import { useVarietyFilter } from "@/lib/use-varieties";
import { useCurrentCrop, viewLabel } from "@/lib/crops";
import { ListChecks, RefreshCcw } from "lucide-react";
import { ToolbarButton } from "@/components/ToolbarButton";
import { ForecastReviewModal } from "@/components/forecast/ForecastReviewModal";
import { regenerateForecast } from "@/lib/forecast-api";
import { isError } from "@/lib/frappe";
import { qty } from "@/lib/format";
import { hasFieldCrops } from "@/lib/field-crops";
import { matchesQuery, todayISO, ymd } from "@/lib/utils";
import { useCropScope } from "@/lib/crop-scope";
import { byScope, switcherShown, unitCrops } from "@/lib/scope-filter";
import { UNIT } from "@/lib/unit-words";

const EMPTY_TOTALS: ForecastTotals = { forecast: 0, forecast_to_date: 0, actual: 0, committed: 0, error_pct: null };

function offsetDays(n: number): string {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return ymd(d);
}
const defaultRange = (): DateRange => ({ from: offsetDays(-56), to: offsetDays(56) });

/**
 * What is expected to be harvested, what was, and what buyers have asked for.
 *
 * Tabs as pills: Overview (KPIs, weekly chart, seasons), Accuracy (per unit),
 * Samples and Commitments (the records behind the numbers). Accuracy is judged
 * per unit over the chosen window.
 */
export function Forecast() {
  const crop = useCurrentCrop();
  // The crop switcher: one crop's lines, blocks, samples and commitments, or all (null).
  const { fieldCrop: scope, crops: scopeCrops } = useCropScope();
  const switcher = switcherShown(scopeCrops);
  // Which crops grow on each block (forecast rows are per block): only needed while the switcher shows.
  const [cropsByUnit, setCropsByUnit] = useState<Map<string, Set<string>> | null>(null);
  const toast = useToast();
  const [tab, setTab] = useState("overview");
  const [range, setRange] = useState<DateRange>(defaultRange);
  const [q, setQ] = useState("");
  const [offOnly, setOffOnly] = useState(false);
  const [variety, setVariety] = useState("");
  // Farm and block narrow the forecast and harvest figures (server side); commitments stay crop-wide.
  const [farm, setFarm] = useState("");
  const [block, setBlock] = useState("");
  const vf = useVarietyFilter(crop.name);
  const [data, setData] = useState<ForecastSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    const r = await forecastSummary(crop.name, range.from, range.to, farm, block);
    setLoading(false);
    if (isError(r)) {
      setFailure(r.error);
      toast(r.error, "error");
      setData((cur) => cur ?? { uom: crop.yield_uom || "", weeks: [], units: [], totals: EMPTY_TOTALS, seasons: [], bands: {} });
      return;
    }
    setFailure(null);
    setData({ ...r, weeks: r.weeks ?? [], units: r.units ?? [], totals: r.totals ?? EMPTY_TOTALS, seasons: r.seasons ?? [] });
  }, [crop.name, crop.yield_uom, range.from, range.to, farm, block, toast]);

  useEffect(() => {
    setData(null);
    void load();
  }, [load]);

  // Another crop has other farms and blocks: start it unfiltered.
  useEffect(() => {
    setFarm("");
    setBlock("");
  }, [crop.name]);

  useEffect(() => {
    let live = true;
    setCropsByUnit(null);
    if (switcher) {
      void listUnits(crop.name)
        .then((r) => live && !isError(r) && setCropsByUnit(unitCrops((r as { units: Parameters<typeof unitCrops>[0] }).units)))
        .catch(() => {});
    }
    return () => {
      live = false;
    };
  }, [crop.name, switcher]);

  // A section with named crops: each crop is totalled in its own unit (Pieces, Kg), never into one number.
  const byCrop = hasFieldCrops(crop);
  const uom = byCrop ? "" : data?.uom || crop.yield_uom || "";
  const unitLabel = UNIT;
  const canEdit = crop.boot.can_plan || crop.boot.can_manage;
  const canManage = !!crop.boot.can_manage;
  const [reviewing, setReviewing] = useState(false);
  const [regenerating, setRegenerating] = useState(false);

  async function regenerate() {
    setRegenerating(true);
    const r = await regenerateForecast(crop.name, farm, block);
    setRegenerating(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    const skipped = r.skipped.length ? `, ${r.skipped.length} skipped` : "";
    toast(`${r.written} forecast${r.written === 1 ? "" : "s"} regenerated${r.locked ? `, ${r.locked} locked left alone` : ""}${skipped}`, "ok");
    await load();
  }
  const varietyUnits = useMemo(
    () =>
      (data?.units ?? []).filter(
        (u) => (!variety || vf.byUnit.get(u.unit) === variety) && (!scope || !!cropsByUnit?.get(u.unit)?.has(scope)),
      ),
    [data, variety, vf.byUnit, scope, cropsByUnit],
  );
  const byCropRows = useMemo(() => byScope(data?.by_crop ?? [], scope), [data, scope]);
  // The weekly chart is crop-wide; with a variety or a crop chosen the totals are summed from its blocks.
  const totals = useMemo<ForecastTotals>(() => {
    const base = data?.totals ?? EMPTY_TOTALS;
    if (!variety && !scope) return base;
    const forecast = varietyUnits.reduce((t, u) => t + u.forecast, 0);
    const toDate = varietyUnits.reduce((t, u) => t + u.forecast_to_date, 0);
    const actual = varietyUnits.reduce((t, u) => t + u.actual, 0);
    // Commitments are per crop, not per block: a scoped crop takes its own line's.
    const committed = scope ? byCropRows.reduce((t, r) => t + r.committed, 0) : base.committed;
    return { forecast, forecast_to_date: toDate, actual, committed, error_pct: toDate > 0 ? Math.round(((actual - toDate) / toDate) * 1000) / 10 : null };
  }, [data, variety, scope, varietyUnits, byCropRows]);
  const first = firstLoad(loading, !!data);
  // Filter options: the farms the crop's blocks sit on, and the blocks of the chosen farm.
  const farms = useMemo(() => [...new Set((data?.blocks ?? []).map((b) => b.farm).filter((f): f is string => !!f))], [data]);
  const blockOptions = useMemo(() => (data?.blocks ?? []).filter((b) => !farm || b.farm === farm).map((b) => b.unit), [data, farm]);
  const placeScoped = !!farm || !!block;
  const lim = errorLimits(data?.bands);

  const series = useMemo(() => {
    const w = data?.weeks ?? [];
    const today = todayISO();
    // `realised` series (actual, error) stop at today: weeks still to come have nothing to compare.
    const pts = (f: (x: (typeof w)[number]) => number | null, realised = false) =>
      flagCurrentWeek(
        w.flatMap((x) => {
          const v = f(x);
          return v == null || (realised && x.week_start > today) ? [] : [{ week: x.week_start, value: v }];
        }),
      ) ?? [];
    return {
      forecast: pts((x) => x.forecast),
      actual: pts((x) => x.actual, true),
      committed: pts((x) => x.committed),
      error: pts((x) => (x.error_pct == null ? null : Math.abs(x.error_pct)), true),
      cover: pts((x) => (x.forecast > 0 ? (x.committed / x.forecast) * 100 : null)),
    };
  }, [data]);

  const offTarget = useMemo(() => varietyUnits.filter((u) => errorTone(u.error_pct, data?.bands) === "poor").length, [varietyUnits, data?.bands]);
  const cover = totals.forecast > 0 ? (totals.committed / totals.forecast) * 100 : null;

  const units = useMemo(
    () =>
      varietyUnits
        .filter((u) => !q || matchesQuery(u.unit, q))
        .filter((u) => !offOnly || errorTone(u.error_pct, data?.bands) !== "good")
        .sort((a, b) => Math.abs(b.error_pct ?? 0) - Math.abs(a.error_pct ?? 0)),
    [varietyUnits, q, offOnly],
  );

  const dirty = range.from !== defaultRange().from || range.to !== defaultRange().to || !!q || offOnly || !!variety || placeScoped;
  const clear = () => {
    setRange(defaultRange());
    setQ("");
    setOffOnly(false);
    setVariety("");
    setFarm("");
    setBlock("");
  };

  return (
    <Tabs value={tab} onValueChange={setTab} className="flex min-w-0 flex-1 flex-col">
      <PageShell
        title={viewLabel("forecast", crop)}
        eyebrow={crop.name}
        tab={tab}
        description={`Expected ${uom ? uom + " " : ""}harvest by week against what came in and what buyers have committed.`}
        tabs={
          <TabsList>
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="accuracy">Accuracy</TabsTrigger>
            <TabsTrigger value="samples">Samples</TabsTrigger>
            <TabsTrigger value="commitments">Commitments</TabsTrigger>
          </TabsList>
        }
        filters={[
          { key: "q", tabs: ["accuracy"], node: <SearchInput size="md" value={q} onChange={setQ} placeholder={`Search ${unitLabel.toLowerCase()}s`} className="w-48" /> },
          {
            key: "off",
            tabs: ["accuracy"],
            node: (
              <TogglePill pressed={offOnly} onPressedChange={setOffOnly}>
                {lim.good != null ? `Off by more than ${lim.good}%` : "Off forecast"}
              </TogglePill>
            ),
          },
          ...(vf.options.length
            ? [{ key: "variety", tabs: ["overview", "accuracy"], node: <FilterSelect label="Variety" value={variety} onChange={setVariety} options={vf.options} allLabel="All varieties" /> }]
            : []),
          { key: "farm", tabs: ["overview", "accuracy"], node: <FilterSelect label="Farm" value={farm} onChange={(v) => { setFarm(v); setBlock(""); }} options={farms} allLabel="All farms" /> },
          { key: "block", tabs: ["overview", "accuracy"], node: <FilterSelect label={unitLabel} value={block} onChange={setBlock} options={blockOptions} allLabel={`All ${unitLabel.toLowerCase()}s`} /> },
          { key: "range", tabs: ["overview", "accuracy"], node: <DateRangePicker label="Period" value={range} onChange={setRange} /> },
        ]}
        actions={
          <>
            <ClearFiltersPill active={dirty} onClear={clear} />
            <RefreshButton onClick={load} loading={loading} label="the forecast" />
            <ToolbarButton onClick={() => setReviewing(true)}>
              <ListChecks className="h-4 w-4" /> Review
            </ToolbarButton>
            {canManage && (
              <ToolbarButton onClick={() => void regenerate()} disabled={regenerating}>
                <RefreshCcw className={regenerating ? "h-4 w-4 animate-spin" : "h-4 w-4"} /> Regenerate
              </ToolbarButton>
            )}
          </>
        }
      >
        {failure && (
          <div role="alert" className="rounded-[var(--sd-radius-toast)] bg-[var(--sd-alert-error)] px-4 py-3 text-[13px] font-medium text-[var(--sd-ink)]">
            {failure}
          </div>
        )}

        <TabsContent value="overview" className="mt-0 flex flex-col gap-6">
          {byCrop && (
            <Card>
              <CardHeaderRow>
                <CardHeading>
                  <CardTitle>By crop</CardTitle>
                  <CardDescription>Each crop in its own unit for this period.</CardDescription>
                </CardHeading>
              </CardHeaderRow>
              <CardContent className="pt-0">
                {!data ? <RowsSkeleton rows={4} /> : byCropRows.length === 0 ? (
                  <p className="px-1 py-6 text-center text-[13px] text-[var(--sd-muted)]">No forecasts or harvests for this period.</p>
                ) : (
                  <CropTotals rows={byCropRows} bands={data.bands} crops={crop.field_crops} />
                )}
              </CardContent>
            </Card>
          )}
          {!byCrop && (<><div className="grid grid-cols-2 gap-4 xl:grid-cols-3">
            <KpiCard loading={first} label="Forecast" value={data ? `${qty(totals.forecast)} ${uom}` : "—"} hint="in this period" series={series.forecast} />
            <KpiCard loading={first} label="Actual" value={data ? `${qty(totals.actual)} ${uom}` : "—"} hint="harvested" series={series.actual} goodDirection="up" />
            <KpiCard loading={first} label="Committed" value={data ? `${qty(totals.committed)} ${uom}` : "—"} hint={placeScoped ? "to buyers, whole crop" : "to buyers"} series={series.committed} goodDirection="up" />
            <KpiCard
              loading={first}
              label="Actual vs forecast to date"
              value={data ? vsForecast(totals.error_pct) : "—"}
              tone={data ? ({ good: "accent", fair: "warning", poor: "critical", none: "default" } as const)[errorTone(totals.error_pct, data.bands)] : "default"}
              hint="harvest so far against the forecast for the same weeks"
              series={series.error}
              goodDirection="down"
              deltaLabel="weekly miss"
            />
            <KpiCard
              loading={first}
              label="Buyer cover"
              value={cover == null ? "—" : `${cover.toFixed(0)}%`}
              hint={placeScoped ? "whole-crop commitments against this forecast" : "committed as a share of forecast"}
              series={series.cover}
              goodDirection="up"
            />
            <KpiCard
              loading={first}
              label={`${unitLabel}s off target`}
              value={data ? offTarget : "—"}
              hint={lim.fair != null ? `more than ${lim.fair}% from forecast` : "beyond the forecast error bands"}
              tone={offTarget ? "warning" : "good"}
            />
          </div>

          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Weekly forecast, actual and committed</CardTitle>
                <CardDescription>Hover a week for the figures behind it. Weeks start on Monday.</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent className="pt-0">
              {!data ? <ChartSkeleton height={FORECAST_CHART_HEIGHT} /> : <ForecastChart weeks={data.weeks} uom={uom} today={todayISO()} />}
            </CardContent>
          </Card>

          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Seasons</CardTitle>
                <CardDescription>Harvest per year.</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent className="pt-0">
              {!data ? <ChartSkeleton height={SEASONS_CHART_HEIGHT} /> : <SeasonsChart seasons={data.seasons} uom={uom} />}
            </CardContent>
          </Card>
          </>)}
        </TabsContent>

        <TabsContent value="accuracy" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Accuracy by {unitLabel.toLowerCase()}</CardTitle>
                <CardDescription>How close the forecast was to what was harvested, furthest off first.</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent className="pt-0">
              {!data ? (
                <RowsSkeleton rows={5} />
              ) : data.units.length === 0 ? (
                <p className="px-1 py-6 text-center text-[13px] text-[var(--sd-muted)]">No forecasts to compare for this period.</p>
              ) : units.length === 0 ? (
                <p className="px-1 py-6 text-center text-[13px] text-[var(--sd-muted)]">Nothing matches these filters.</p>
              ) : (
                <AccuracyTable units={units} uom={uom} unitLabel={unitLabel} bands={data?.bands} />
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="samples" className="mt-0">
          <Card>
            <CardContent className="pt-5">
              <SamplesPanel crop={crop.name} unitLabel={unitLabel} canEdit={canEdit} onSaved={load} scope={scope} />
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="commitments" className="mt-0">
          <Card>
            <CardContent className="pt-5">
              <CommitmentsPanel crop={crop.name} uom={uom} fieldCrops={byCrop ? crop.field_crops : undefined} canEdit={canEdit} canSeePay={crop.boot.can_see_pay} onSaved={load} scope={scope} />
            </CardContent>
          </Card>
        </TabsContent>
        {reviewing && (
          <ForecastReviewModal
            crop={crop.name}
            farm={farm}
            block={block}
            farms={farms}
            blocks={data?.blocks ?? []}
            unitLabel={unitLabel}
            onClose={() => setReviewing(false)}
            onChanged={load}
          />
        )}
      </PageShell>
    </Tabs>
  );
}
