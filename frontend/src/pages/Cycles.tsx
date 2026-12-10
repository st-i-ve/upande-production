import { useCallback, useEffect, useMemo, useState } from "react";
import { cropLabel, cropPickerOptions, hasFieldCrops } from "@/lib/field-crops";
import { Plus } from "lucide-react";
import { ClearFiltersPill } from "@/components/ClearFiltersPill";
import { FilterSelect } from "@/components/FilterSelect";
import { KpiCard } from "@/components/KpiCard";
import { RowsSkeleton, firstLoad } from "@/components/Loading";
import { PageShell } from "@/components/PageShell";
import { RefreshButton } from "@/components/RefreshButton";
import { ScrollTable, STICKY_HEAD } from "@/components/ScrollTable";
import { SearchInput } from "@/components/SearchInput";
import { ToolbarButton } from "@/components/ToolbarButton";
import { useToast } from "@/components/Toast";
import { StatusPill } from "@/components/blocks/StatusPill";
import { BODY_ROW, TD, TDR, TH, THEAD_ROW, THR } from "@/components/blocks/tableStyles";
import { CycleActualsDialog } from "@/components/cycles/CycleActualsDialog";
import { CycleStageDialog } from "@/components/cycles/CycleStageDialog";
import { StageChip } from "@/components/varieties/StageChip";
import { listRules, listVarieties, type ActivityRule, type Variety } from "@/lib/varieties-api";
import { CycleGantt } from "@/components/cycles/CycleGantt";
import { AddCycleDialog } from "@/components/cycles/AddCycleDialog";
import { ClearBlockDialog } from "@/components/cycles/ClearBlockDialog";
import { DeleteCycleDialog } from "@/components/cycles/DeleteCycleDialog";
import { EditCycleDialog } from "@/components/cycles/EditCycleDialog";
import { CYCLE_STATUSES, NewCycleDialog } from "@/components/cycles/NewCycleDialog";
import { Card, CardContent, CardDescription, CardHeaderRow, CardHeading, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { harvestPatternLabel, listCycles, listUnits, type Cycle, type UnitRow } from "@/lib/api";
import { useCurrentCrop, viewLabel } from "@/lib/crops";
import { canAddCycle, canManageCycles, hasNewCycleTab } from "@/lib/cycle-setup-api";
import { isError } from "@/lib/frappe";
import { ha, qty, shortDate } from "@/lib/format";
import { changeSummary } from "@/lib/cycle-changes";
import { cn, matchesQuery, ymd } from "@/lib/utils";
import { useCropScope } from "@/lib/crop-scope";
import { useKeyEvents } from "@/lib/key-events-api";
import { useCycleExpiry, type CycleExpiry } from "@/lib/cycle-expiry-api";
import { ExpiryBadge, NoLengthHint } from "@/components/cycles/ExpiryBadge";
import { effectiveCrop, switcherShown } from "@/lib/scope-filter";
import { UNIT, UNITS } from "@/lib/unit-words";

const ALL = "";
const WEEKS = 12;

/** The Monday-start week ends of the last WEEKS weeks, oldest first. */
function weekEnds(): string[] {
  const out: string[] = [];
  const now = new Date();
  for (let i = WEEKS - 1; i >= 0; i--) {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i * 7);
    out.push(ymd(d));
  }
  return out;
}

/** A cycle counts as running on `day` between its start and its harvest end (or, with none, while not Closed). */
function runningOn(c: Cycle, day: string): boolean {
  if (c.status === "Planned" && c.start_date > day) return false;
  if (c.start_date > day) return false;
  if (c.expected_harvest_end) return c.expected_harvest_end >= day;
  return c.status !== "Closed";
}

/** Hectares under running cycles: a block with several cycles counts at most its own area. */
function areaByUnit(running: Cycle[], units: UnitRow[]): number {
  const sums = new Map<string, number>();
  for (const c of running) sums.set(c.unit, (sums.get(c.unit) ?? 0) + (c.area_ha || 0));
  const cap = new Map(units.map((u) => [u.name, u.area_ha || 0]));
  let total = 0;
  for (const [unit, a] of sums) total += cap.get(unit) ? Math.min(a, cap.get(unit)!) : a;
  return total;
}

export function Cycles() {
  const crop = useCurrentCrop();
  // The crop switcher scopes the cycles; while it shows, the page's own Crop filter would duplicate it.
  const { fieldCrop: scope, crops: scopeCrops } = useCropScope();
  const switcher = switcherShown(scopeCrops);
  const toast = useToast();
  const accent = crop.accent_color || "#3f7d3a";
  const addable = canAddCycle(crop);
  const canEdit = canManageCycles(crop);
  const fullDialog = addable && hasNewCycleTab(crop);
  const [cycles, setCycles] = useState<Cycle[] | null>(null);
  const [units, setUnits] = useState<UnitRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState(ALL);
  const [unit, setUnit] = useState(ALL);
  const [q, setQ] = useState("");
  const [tab, setTab] = useState("timeline");
  const [creating, setCreating] = useState(false);
  const [addingExisting, setAddingExisting] = useState(false);
  const [editing, setEditing] = useState<Cycle | null>(null);
  const [deleting, setDeleting] = useState<Cycle | null>(null);
  const [clearing, setClearing] = useState<string | null>(null);
  const [variety, setVariety] = useState(ALL);
  const [localCrop, setLocalCrop] = useState(ALL);
  const fieldCrop = effectiveCrop(scope, localCrop, switcher);
  const [varieties, setVarieties] = useState<Variety[]>([]);
  const [rules, setRules] = useState<ActivityRule[]>([]);
  const [picked, setPicked] = useState<Cycle | null>(null);
  const [recording, setRecording] = useState<Cycle | null>(null);
  // The "Overdue cycles" card narrows the list to cycles past their expected end.
  const [overdueOnly, setOverdueOnly] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    const r = await listCycles(crop.name, unit || null, status || null);
    setLoading(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    setCycles((r as { cycles: Cycle[] }).cycles);
  }, [crop.name, unit, status, toast]);

  useEffect(() => {
    void load();
  }, [load]);

  // Units feed the filter and the dialog; a failure costs those, not the list.
  useEffect(() => {
    let live = true;
    setUnit(ALL);
    void listUnits(crop.name).then((r) => {
      if (!live) return;
      if (isError(r)) toast(r.error, "error");
      else setUnits((r as { units: UnitRow[] }).units);
    });
    return () => {
      live = false;
    };
  }, [crop.name, toast]);

  // A variety of another crop would match nothing once the scope changes.
  useEffect(() => setVariety(ALL), [scope]);

  // Varieties feed the filter and the form; rules give the pre-harvest window on the timeline.
  useEffect(() => {
    let live = true;
    setVariety(ALL);
    void listVarieties(crop.name).then((r) => live && !isError(r) && setVarieties(r.varieties));
    void listRules(crop.name).then((r) => live && !isError(r) && setRules(r.rules));
    return () => {
      live = false;
    };
  }, [crop.name]);

  const preHarvestDays = useCallback(
    (c: Cycle) =>
      Math.max(
        0,
        ...rules
          .filter((r) => Number(r.enabled) && r.rule_type === "Not within days before harvest" && (!r.variety || r.variety === c.variety))
          .map((r) => Number(r.days) || 0),
      ),
    [rules],
  );
  const withCrops = hasFieldCrops(crop);
  const cropOptions = useMemo(() => cropPickerOptions(crop.field_crops, { includeDisabled: true }), [crop.field_crops]);
  const varietyOptions = useMemo(
    () => varieties.filter((v) => !fieldCrop || v.field_crop === fieldCrop).map((v) => ({ value: v.name, label: v.variety_name })),
    [varieties, fieldCrop],
  );

  const unitOptions = useMemo(() => units.map((u) => u.name), [units]);
  const statusOptions = useMemo(() => CYCLE_STATUSES.map((s) => ({ value: s, label: s })), []);

  // When each running cycle should end; refetched with the cycles.
  const expiry = useCycleExpiry(crop.name, cycles);
  const overdueCount = useMemo(() => (cycles ?? []).filter((c) => expiry.get(c.name)?.level === "overdue").length, [cycles, expiry]);

  const shown = useMemo(
    () =>
      (cycles ?? []).filter(
        (c) =>
          (!overdueOnly || expiry.get(c.name)?.level === "overdue") &&
          (!variety || c.variety === variety) &&
          (!fieldCrop || c.field_crop === fieldCrop) &&
          (!q || matchesQuery(`${c.name} ${c.title} ${c.unit} ${c.item ?? ""} ${c.field_crop ?? ""} ${c.variety ?? ""} ${c.current_stage ?? ""} ${c.protocol ?? ""}`, q)),
      ),
    [cycles, q, variety, fieldCrop, overdueOnly, expiry],
  );

  const kpis = useMemo(() => {
    const all = shown;
    const running = all.filter((c) => c.status === "Active" || c.status === "Harvesting");
    const ends = weekEnds();
    const countSeries = ends.map((d) => ({ week: d, value: all.filter((c) => runningOn(c, d)).length }));
    const areaSeries = ends.map((d) => ({ week: d, value: all.filter((c) => runningOn(c, d)).reduce((t, c) => t + (c.area_ha || 0), 0) }));
    return {
      running: running.length,
      harvesting: all.filter((c) => c.status === "Harvesting").length,
      planned: all.filter((c) => c.status === "Planned").length,
      area: areaByUnit(running, units),
      countSeries,
      areaSeries,
      noProtocol: running.filter((c) => !c.protocol).length,
    };
  }, [shown, units]);

  // Key events for the timeline: from the earliest cycle start to two years ahead (room for the next cycles), every farm.
  const eventRange = useMemo(() => {
    const starts = (cycles ?? []).map((c) => c.start_date).filter((d): d is string => !!d).sort();
    if (!starts.length) return null;
    const ahead = new Date();
    ahead.setFullYear(ahead.getFullYear() + 2);
    return { frm: starts[0].slice(0, 10), to: ymd(ahead) };
  }, [cycles]);
  const keyEvents = useKeyEvents(crop.name, null, eventRange?.frm ?? null, eventRange?.to ?? null, cycles);

  const first = firstLoad(loading, !!cycles);
  // The switcher's scope is not one of the page's filters: Clear leaves it alone.
  const ownFilters = !!status || !!unit || !!q || !!variety || overdueOnly || (!switcher && !!localCrop);
  const filtered = ownFilters || !!fieldCrop;
  const unitWord = UNITS.toLowerCase();
  const empty = !!cycles && shown.length === 0;

  const emptyText = filtered ? "No cycles match these filters." : `No crop cycles for ${crop.name} yet. Use New cycle to start one.`;

  return (
    <Tabs value={tab} onValueChange={setTab} className="flex min-w-0 flex-1 flex-col">
      <PageShell
        title={viewLabel("cycles", crop)}
        eyebrow={crop.name}
        tabs={
          <TabsList>
            <TabsTrigger value="timeline">Timeline</TabsTrigger>
            <TabsTrigger value="list">List</TabsTrigger>
          </TabsList>
        }
        actions={
          <>
            <SearchInput size="md" value={q} onChange={setQ} placeholder="Search cycles" className="w-48" />
            <FilterSelect aria-label="Status" value={status} options={statusOptions} onChange={setStatus} allLabel="All statuses" />
            {withCrops && !switcher && <FilterSelect label="Crop" value={fieldCrop} options={cropOptions} onChange={(c) => { setLocalCrop(c); setVariety(ALL); }} allLabel="All crops" />}
            {varietyOptions.length > 0 && <FilterSelect label="Variety" value={variety} options={varietyOptions} onChange={setVariety} allLabel="All varieties" />}
            <FilterSelect aria-label={UNIT} value={unit} options={unitOptions} onChange={setUnit} allLabel={`All ${unitWord}`} />
            <ClearFiltersPill
              active={ownFilters}
              onClear={() => {
                setStatus(ALL);
                setUnit(ALL);
                setVariety(ALL);
                setLocalCrop(ALL);
                setQ("");
                setOverdueOnly(false);
              }}
            />
            <RefreshButton onClick={load} loading={loading} label="the cycles" />
            <ToolbarButton onClick={() => setCreating(true)}>
              <Plus className="h-4 w-4" />
              {fullDialog ? "Add crop cycle" : "New cycle"}
            </ToolbarButton>
            {addable && !fullDialog && (
              <ToolbarButton onClick={() => setAddingExisting(true)}>
                <Plus className="h-4 w-4" />
                Add existing cycle
              </ToolbarButton>
            )}
          </>
        }
        description={`A unit can run several cycles at once. A protocol on the cycle drives its weekly plan.`}
      >
        <div className="grid grid-cols-2 gap-4 xl:grid-cols-5">
          <KpiCard loading={first} label="Running cycles" value={kpis.running} hint={`${kpis.planned} planned next`} series={kpis.countSeries} goodDirection="up" deltaLabel="vs 1 week ago" />
          <KpiCard loading={first} label="In harvest" value={kpis.harvesting} hint="cycles picking now" tone={kpis.harvesting ? "accent" : "default"} />
          <KpiCard loading={first} label="Area in cycle" value={`${ha(kpis.area)} ha`} hint={`across ${unitWord}`} series={kpis.areaSeries} goodDirection="up" deltaLabel="vs 1 week ago" />
          <KpiCard
            loading={first}
            label="Without protocol"
            value={kpis.noProtocol}
            hint={kpis.noProtocol ? "running cycles with no weekly plan source" : "every running cycle has one"}
            tone={kpis.noProtocol ? "warning" : "good"}
          />
          <button
            type="button"
            data-testid="overdue-card"
            aria-pressed={overdueOnly}
            title={overdueOnly ? "Show every cycle" : "Show only the overdue cycles"}
            onClick={() => setOverdueOnly((v) => !v)}
            className={cn("rounded-[var(--sd-radius-lg)] text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/30", overdueOnly && "ring-2 ring-[var(--sd-expiry-overdue)]")}
          >
            <KpiCard
              loading={first}
              label="Overdue cycles"
              value={overdueCount}
              hint={overdueOnly ? "showing only these; click to show all" : overdueCount ? "past their expected end; click to list" : "none past their expected end"}
              tone={overdueCount ? "critical" : "good"}
              className="h-full"
            />
          </button>
        </div>

        <TabsContent value="timeline" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Stage timeline</CardTitle>
                <CardDescription>{cycles ? `${qty(shown.length)} shown, running first` : "Loading…"}</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              {first ? <RowsSkeleton rows={6} /> : empty ? <p className="text-[13px] text-[var(--sd-muted)]">{emptyText}</p> : <CycleGantt withCrops={withCrops} cycles={shown} accent={accent} unitLabel={UNIT} preHarvestDays={preHarvestDays} onSelect={setPicked} keyEvents={keyEvents} expiry={expiry} />}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="list" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Cycles</CardTitle>
                <CardDescription>{cycles ? `${qty(shown.length)} shown, newest first` : "Loading…"}</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              {first ? (
                <RowsSkeleton rows={6} />
              ) : empty ? (
                <p className="text-[13px] text-[var(--sd-muted)]">{emptyText}</p>
              ) : (
                <CycleTable withCrops={withCrops} expiry={expiry} cycles={shown} unitLabel={UNIT} accent={accent} onSelect={setPicked} onRecord={crop.boot.can_plan ? setRecording : undefined} />
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {picked && (
          <CycleStageDialog cycle={picked} accent={accent} canRecord={crop.boot.can_plan} canCutBack={!!crop.boot.is_manager} onRecordDates={crop.boot.can_plan ? () => { setRecording(picked); setPicked(null); } : undefined} onEdit={canEdit ? () => { setEditing(picked); setPicked(null); } : undefined} onDelete={canEdit ? () => { setDeleting(picked); setPicked(null); } : undefined} onClear={canEdit ? () => { setClearing(picked.unit); setPicked(null); } : undefined} onClose={() => setPicked(null)} onChanged={() => void load()} />
        )}

        {recording && <CycleActualsDialog cycle={recording} onClose={() => setRecording(null)} onSaved={() => void load()} />}

        {editing && <EditCycleDialog cycle={editing} crop={crop} units={units} onClose={() => setEditing(null)} onSaved={() => void load()} />}

        {clearing && <ClearBlockDialog unit={clearing} isManager={!!crop.boot.is_manager} onClose={() => setClearing(null)} onDone={() => void load()} />}

        {deleting && <DeleteCycleDialog cycle={deleting} isManager={!!crop.boot.is_manager} onClose={() => setDeleting(null)} onDone={() => void load()} />}

        {addable && (
          <AddCycleDialog
            crop={crop}
            units={units}
            defaultUnit={unit || undefined}
            open={fullDialog ? creating : addingExisting}
            onOpenChange={fullDialog ? setCreating : setAddingExisting}
            onSaved={() => void load()}
          />
        )}
        {!fullDialog && (
        <NewCycleDialog
          crop={crop}
          units={units.map((u) => ({ name: u.name, is_group: !!u.is_group }))}
          defaultUnit={unit || undefined}
          open={creating}
          onOpenChange={setCreating}
          onSaved={() => void load()}
        />
        )}
      </PageShell>
    </Tabs>
  );
}

function CycleTable({ cycles, unitLabel, accent, onSelect, onRecord, withCrops = false, expiry }: { expiry?: Map<string, CycleExpiry>; withCrops?: boolean; cycles: Cycle[]; unitLabel: string; accent: string; onSelect: (c: Cycle) => void; onRecord?: (c: Cycle) => void }) {
  return (
    <ScrollTable tall>
      <table className="w-full min-w-[1100px] text-[13px]">
        <thead>
          <tr className={cn(THEAD_ROW, STICKY_HEAD)}>
            <th className={TH}>Cycle</th>
            <th className={TH}>{unitLabel}</th>
            <th className={TH}>Variety</th>
            <th className={TH}>Stage</th>
            <th className={TH}>Harvest pattern</th>
            <th className={TH}>Started</th>
            <th className={TH}>Harvest window</th>
            <th className={THR}>Area (ha)</th>
            <th className={THR}>Trees</th>
            <th className={TH}>Protocol</th>
            <th className={TH}>Flowering</th>
            <th className={TH}>Status</th>
            {onRecord && <th className={TH}><span className="sr-only">Record dates</span></th>}
          </tr>
        </thead>
        <tbody>
          {cycles.map((c) => (
            <tr key={c.name} className={BODY_ROW}>
              <td className={TD}>
                <div className="font-medium text-[var(--sd-ink)]">{withCrops && c.field_crop ? cropLabel(c.field_crop, c.variety, null, c.sub_crop) : c.item || c.title || c.name}</div>
                <div className="text-[11px] tabular-nums text-[var(--sd-quiet)]">
                  {c.name}
                  {(c.cycle_no ?? 1) > 1 ? ` · cycle ${c.cycle_no}` : ""}
                  {c.existing_cycle ? " · existing cycle" : ""}
                </div>
                {c.pending_request && (
                  <div
                    data-testid={`pending-chip-${c.name}`}
                    title={c.pending_request.action === "Delete" ? "Delete requested" : changeSummary(c.pending_request.changes)}
                    className="mt-0.5 inline-block rounded-full bg-[var(--sd-alert-warn)] px-2 py-0.5 text-[11px] text-[var(--sd-sev-high)]"
                  >
                    Change pending · {c.pending_request.requested_by}
                  </div>
                )}
                {(c.flags ?? []).map((f) => (
                  <div key={f} className="text-[11px] text-[var(--sd-sev-high)]">{f}</div>
                ))}
                {!!Number(c.due_for_uprooting) && <div className="text-[11px] font-medium text-[var(--sd-sev-high)]">Due for uprooting</div>}
                <ExpiryBadge row={expiry?.get(c.name)} />
                <NoLengthHint row={expiry?.get(c.name)} />
                {c.proposed_next_cycle && <div className="text-[11px] text-[var(--sd-quiet)]">Next: {c.proposed_next_cycle}</div>}
              </td>
              <td className={TD}>{c.unit}</td>
              <td className={TD}>{c.variety || "—"}</td>
              <td className={TD}>
                {c.current_stage ? (
                  <button type="button" aria-label={`Stages of ${c.name}`} onClick={() => onSelect(c)}>
                    <StageChip stage={c.current_stage} accent={accent} />
                  </button>
                ) : (
                  <button type="button" className="text-[var(--sd-quiet)] hover:underline" onClick={() => onSelect(c)}>—</button>
                )}
              </td>
              <td className={cn(TD, "text-[var(--sd-muted)]")}>{harvestPatternLabel(c.harvest_pattern)}</td>
              <td className={cn(TD, "tabular-nums")}>{shortDate(c.start_date)}</td>
              <td className={cn(TD, "tabular-nums text-[var(--sd-muted)]")}>
                {c.expected_harvest_start ? `${shortDate(c.expected_harvest_start)} – ${shortDate(c.expected_harvest_end)}` : "—"}
              </td>
              <td className={TDR}>{ha(c.area_ha)}</td>
              <td className={TDR}>{c.plant_count ? qty(c.plant_count) : "—"}</td>
              <td className={cn(TD, "text-[var(--sd-muted)]")}>{c.protocol || "—"}</td>
              <td className={cn(TD, "tabular-nums text-[var(--sd-muted)]")}>
                {c.actual_flowering_date ? shortDate(c.actual_flowering_date) : c.expected_flowering_date ? `exp. ${shortDate(c.expected_flowering_date)}` : "—"}
              </td>
              <td className={TD}>
                <StatusPill status={c.status} />
              </td>
              {onRecord && (
                <td className={TD}>
                  <button type="button" aria-label={`Record dates for ${c.name}`} className="text-[12px] text-[var(--sd-muted)] underline-offset-2 hover:underline" onClick={() => onRecord(c)}>
                    Record dates
                  </button>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollTable>
  );
}
