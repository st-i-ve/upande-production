import { StageChip } from "@/components/varieties/StageChip";
import { cropLabel, hasFieldCrops } from "@/lib/field-crops";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronDown, ChevronRight, Plus, Scale, TriangleAlert } from "lucide-react";
import { ClearFiltersPill } from "@/components/ClearFiltersPill";
import { FilterSelect } from "@/components/FilterSelect";
import { KpiCard, KpiGrid } from "@/components/KpiCard";
import { TableRowsSkeleton, firstLoad } from "@/components/Loading";
import { PageShell } from "@/components/PageShell";
import { RefreshButton } from "@/components/RefreshButton";
import { ScrollTable, STICKY_HEAD } from "@/components/ScrollTable";
import { SearchInput } from "@/components/SearchInput";
import { TogglePill } from "@/components/TogglePill";
import { ToolbarButton } from "@/components/ToolbarButton";
import { useToast } from "@/components/Toast";
import { StatusPill } from "@/components/blocks/StatusPill";
import { ClearBlockDialog } from "@/components/cycles/ClearBlockDialog";
import { AddCycleDialog } from "@/components/cycles/AddCycleDialog";
import { MergeUnitsDialog } from "@/components/blocks/MergeUnitsDialog";
import { SplitUnitDialog } from "@/components/blocks/SplitUnitDialog";
import { UnitDrawer } from "@/components/blocks/UnitDrawer";
import { HarvestsPanel } from "@/components/harvest/HarvestsPanel";
import { RecordHarvestDialog } from "@/components/harvest/RecordHarvestDialog";
import { BODY_ROW, TD, TDR, TH, THEAD_ROW, THR } from "@/components/blocks/tableStyles";
import { Panel } from "@/components/overview/Panel";
import { LeafEmpty } from "@/components/LeafArt";
import { BlockFigure } from "@/components/BlockFigure";
import { cycleFlags, getOverview, listUnits, type OverviewBlock, type RunningCycle, type UnitRow } from "@/lib/api";
import { canAddCycle, canManageCycles, hasNewCycleTab } from "@/lib/cycle-setup-api";
import { blockLinks } from "@/lib/blockcost-api";
import { cropUsesCycles, useCurrentCrop, viewLabel } from "@/lib/crops";
import { countedUnits, unitPlural } from "@/lib/unit-words";
import { isError } from "@/lib/frappe";
import { ha, qty } from "@/lib/format";
import { cn, matchesQuery } from "@/lib/utils";
import { useCropScope } from "@/lib/crop-scope";
import { byScope, unitInScope } from "@/lib/scope-filter";

/** What a block row shows of each running cycle. */
type CycleLine = { name: string } & Partial<Pick<RunningCycle, "variety" | "field_crop" | "sub_crop" | "item" | "current_stage">>;

interface Node {
  unit: UnitRow;
  depth: number;
}

/** Depth-first flatten: parents first, children indented. `keep` limits the
 *  rows to a set (matches and their ancestors); collapsed groups skip their
 *  children unless a filter is active. */
function flatten(units: UnitRow[], collapsed: Set<string>, keep: Set<string> | null): Node[] {
  const names = new Set(units.map((u) => u.name));
  const kids = new Map<string | null, UnitRow[]>();
  for (const u of units) {
    const key = u.parent && names.has(u.parent) ? u.parent : null;
    kids.set(key, [...(kids.get(key) ?? []), u]);
  }
  const out: Node[] = [];
  const walk = (key: string | null, depth: number, seen: Set<string>) => {
    for (const u of kids.get(key) ?? []) {
      if (seen.has(u.name)) continue;
      if (keep && !keep.has(u.name)) continue;
      out.push({ unit: u, depth });
      if (keep || !collapsed.has(u.name)) walk(u.name, depth + 1, new Set(seen).add(u.name));
    }
  };
  walk(null, 0, new Set());
  return out;
}

/** The matches plus every ancestor, so a hit still shows where it sits. */
function withAncestors(units: UnitRow[], hits: UnitRow[]): Set<string> {
  const byName = new Map(units.map((u) => [u.name, u]));
  const keep = new Set<string>();
  for (const h of hits) {
    let cur: UnitRow | undefined = h;
    while (cur && !keep.has(cur.name)) {
      keep.add(cur.name);
      cur = cur.parent ? byName.get(cur.parent) : undefined;
    }
  }
  return keep;
}

export function Blocks() {
  const crop = useCurrentCrop();
  // The crop switcher: the blocks growing one crop (with their parents), or every block (null).
  const { fieldCrop: scope } = useCropScope();
  const toast = useToast();
  const accent = crop.accent_color || "#3f7d3a";
  const [units, setUnits] = useState<UnitRow[] | null>(null);
  const [stats, setStats] = useState<Map<string, OverviewBlock>>(new Map());
  const [flagsByUnit, setFlagsByUnit] = useState<Map<string, string[]>>(new Map());
  const [linkProblems, setLinkProblems] = useState<Map<string, string[]>>(new Map());
  const [loading, setLoading] = useState(true);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [cycleOnly, setCycleOnly] = useState(false);
  const [clearing, setClearing] = useState<string | null>(null);
  const [changing, setChanging] = useState<{ unit: string; kind: "split" | "merge" } | null>(null);
  const [adding, setAdding] = useState<{ unit?: string } | null>(null);
  // Record harvest (data entry): from the toolbar (any block) or from a block's drawer (that block).
  const [harvesting, setHarvesting] = useState<{ unit?: string } | null>(null);
  const [harvestsKey, setHarvestsKey] = useState(0);

  const load = useCallback(async () => {
    setLoading(true);
    // Season totals per unit are a bonus column set; the list never waits on them.
    void getOverview(crop.name)
      .then((o) => {
        if (o && !isError(o)) setStats(new Map(o.blocks.map((b) => [b.unit, b])));
      })
      .catch(() => {});
    // So is the cost centre / warehouse check.
    void blockLinks(crop.name)
      .then((l) => {
        if (l && !isError(l)) setLinkProblems(new Map(l.rows.filter((x) => !x.ok).map((x) => [x.unit, x.problems])));
      })
      .catch(() => {});
    // Manager flags are a bonus too.
    if (cropUsesCycles(crop)) {
      void cycleFlags(crop.name)
        .then((f) => {
          if (f && !isError(f)) setFlagsByUnit(new Map((f as { rows: { unit: string; flags: string[] }[] }).rows.map((x) => [x.unit, x.flags])));
        })
        .catch(() => {});
    }
    const r = await listUnits(crop.name);
    setLoading(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    setUnits((r as { units: UnitRow[] }).units);
  }, [crop, toast]);

  useEffect(() => {
    setUnits(null);
    setOpen(null);
    setStats(new Map());
    setFlagsByUnit(new Map());
    setLinkProblems(new Map());
    void load();
  }, [load]);

  const dirty = !!query || !!status || !!type || cycleOnly;
  const rows = useMemo(() => {
    const all = units ?? [];
    if (!dirty && !scope) return flatten(all, collapsed, null);
    const hits = all.filter(
      (u) =>
        (!scope || (!u.is_group && unitInScope(u, scope))) &&
        matchesQuery(`${u.name} ${u.item ?? ""} ${u.field_crop ?? ""} ${u.variety ?? ""} ${u.current_stage ?? ""} ${usesCycles ? u.current_cycle ?? "" : ""}`, query) &&
        (!status || u.status === status) &&
        (!type || u.unit_type === type) &&
        (!usesCycles || !cycleOnly || !!u.current_cycle),
    );
    return flatten(all, collapsed, withAncestors(all, hits));
  }, [units, collapsed, dirty, scope, query, status, type, cycleOnly]);

  const waiting = firstLoad(loading, !!units);
  const plural = unitPlural(crop);
  const statuses = useMemo(() => [...new Set((units ?? []).map((u) => u.status).filter(Boolean))].sort(), [units]);
  const types = useMemo(() => [...new Set((units ?? []).map((u) => u.unit_type).filter(Boolean))].sort(), [units]);

  // Groups hold the area of their children already; count leaves only.
  const leaves = useMemo(() => (units ?? []).filter((u) => !u.is_group && unitInScope(u, scope)), [units, scope]);
  // The count: the primary units (greenhouses, blocks) when a unit type is marked primary, else the leaves.
  const counted = useMemo(() => countedUnits(units ?? [], (u) => !u.is_group).filter((u) => unitInScope(u, scope)), [units, scope]);
  const groupCount = useMemo(
    () => (units ?? []).filter((u) => !!u.is_group && !counted.some((c) => c.name === u.name)).length,
    [units, counted],
  );
  const totalArea = leaves.reduce((s, u) => s + (u.area_ha || 0), 0);
  const usesCycles = cropUsesCycles(crop);
  const addable = usesCycles && canAddCycle(crop);
  const withCycle = leaves.filter((u) => u.current_cycle).length;
  const showDryMatter = !!Number(crop.dry_matter_testing) || (units ?? []).some((u) => u.dry_matter);
  const showReplaced = (units ?? []).some((u) => (u.plants_replaced ?? 0) > 0);
  const cols = 6 + (usesCycles ? 1 : 0) + (showDryMatter ? 1 : 0) + (showReplaced ? 1 : 0);
  const maxArea = Math.max(1, ...(units ?? []).map((u) => u.area_ha || 0));
  const plants = leaves.reduce((s, u) => s + (u.plant_count || 0), 0);

  const toggle = (name: string) =>
    setCollapsed((s) => {
      const n = new Set(s);
      if (!n.delete(name)) n.add(name);
      return n;
    });

  const actions = (
    <>
      <SearchInput size="md" value={query} onChange={setQuery} placeholder={`Search ${plural.toLowerCase()}`} className="w-52" />
      <FilterSelect label="Status" value={status} options={statuses} onChange={setStatus} allLabel="All statuses" />
      {types.length > 1 && <FilterSelect label="Type" value={type} options={types} onChange={setType} allLabel="All types" />}
      {usesCycles && (
        <TogglePill pressed={cycleOnly} onPressedChange={setCycleOnly}>
          With active cycle
        </TogglePill>
      )}
      <ClearFiltersPill
        active={dirty}
        onClear={() => {
          setQuery("");
          setStatus("");
          setType("");
          setCycleOnly(false);
        }}
      />
      <RefreshButton onClick={load} loading={loading} label={`the ${plural.toLowerCase()}`} />
      {usesCycles && (
        <ToolbarButton onClick={() => setHarvesting({})}>
          <Scale className="h-4 w-4" />
          Record harvest
        </ToolbarButton>
      )}
      {addable && (
        <ToolbarButton onClick={() => setAdding({})}>
          <Plus className="h-4 w-4" />
          {hasNewCycleTab(crop) ? "Add crop cycle" : "Add existing cycle"}
        </ToolbarButton>
      )}
    </>
  );

  return (
    <PageShell
      title={viewLabel("blocks", crop)}
      eyebrow={crop.name}
      actions={actions}
      description={
        usesCycles
          ? `Every ${crop.unit_label.toLowerCase()}${crop.parent_unit_label ? ` under each ${crop.parent_unit_label.toLowerCase()}` : ""}, with its current cycle. Open one for its rotation history and recent work.`
          : `Every ${crop.unit_label.toLowerCase()}, with its area, status and recent work. Open one for its latest activity.`
      }
    >
      <KpiGrid cols={usesCycles ? 4 : 3}>
        <KpiCard label={plural} value={units ? counted.length : "—"} hint={units ? `${qty(groupCount)} groups` : undefined} loading={waiting} />
        <KpiCard label="Total area" value={units ? `${ha(totalArea)} ha` : "—"} hint="across all units" loading={waiting} />
        {usesCycles && (
        <KpiCard
          label="With active cycle"
          value={units ? withCycle : "—"}
          hint={units ? `${leaves.length - withCycle} without a cycle` : undefined}
          tone={units && withCycle < leaves.length ? "warning" : "good"}
          loading={waiting}
        />
        )}
        <KpiCard label="Plants" value={units ? qty(plants) : "—"} hint="recorded plant count" loading={waiting} />
      </KpiGrid>

      <Panel
        className="mt-4"
        title={plural}
        hint={units ? `${qty(rows.length)} shown of ${qty(units.length)}` : "Loading…"}
        bodyClassName="px-3 pb-3"
      >
        {units && units.length === 0 ? (
          <div className="grid items-center gap-2 md:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
            <LeafEmpty title={`No ${plural.toLowerCase()} recorded for ${crop.name} yet.`}>
              Once a {crop.unit_label.toLowerCase()} is recorded, this page shows each one like this.
            </LeafEmpty>
            <BlockFigure
              title={`What this page shows for each ${crop.unit_label.toLowerCase()}`}
              accent={accent}
              callouts={[
                { label: "Area", value: "ha of the bed" },
                { label: "Plants", value: "counted" },
                { label: usesCycles ? "Stage" : "Status", value: usesCycles ? "of its cycle" : "today" },
                { label: "Work", value: "open tasks, harvest" },
              ]}
            />
          </div>
        ) : (
          <ScrollTable tall>
            <table className="w-full min-w-[900px] text-[13px]">
              <thead>
                <tr className={cn(THEAD_ROW, STICKY_HEAD)}>
                  <th className={TH}>{crop.unit_label}</th>
                  <th className={TH}>Type</th>
                  <th className={THR}>Area (ha)</th>
                  {usesCycles && <th className={TH}>Current cycle</th>}
                  <th className={TH}>Status</th>
                  <th className={THR}>Open tasks</th>
                  <th className={THR}>Harvest{crop.yield_uom ? ` (${crop.yield_uom})` : ""}</th>
                  {showDryMatter && <th className={THR}>Dry matter</th>}
                  {showReplaced && <th className={THR}>Plants replaced</th>}
                  <th className={TH}>Cost centre</th>
                </tr>
              </thead>
              <tbody>
                {waiting ? (
                  <TableRowsSkeleton cols={cols + 1} rows={7} />
                ) : rows.length === 0 ? (
                  <tr>
                    <td colSpan={cols + 1} className="px-3 py-6 text-center text-[13px] text-[var(--sd-muted)]">
                      Nothing matches these filters.
                    </td>
                  </tr>
                ) : (
                  rows.map(({ unit: u, depth }) => {
                    const group = !!u.is_group;
                    const s = stats.get(u.name);
                    const flags = flagsByUnit.get(u.name) ?? u.flags ?? [];
                    const dm = u.dry_matter;
                    return (
                      <tr
                        key={u.name}
                        className={cn(BODY_ROW, "cursor-pointer hover:bg-[var(--sd-bg-soft)]")}
                        onClick={() => setOpen(u.name)}
                      >
                        <td className={TD}>
                          <div className="flex items-center gap-1.5" style={{ paddingLeft: depth * 20 }}>
                            {group && !dirty ? (
                              <button
                                type="button"
                                aria-label={collapsed.has(u.name) ? `Expand ${u.name}` : `Collapse ${u.name}`}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  toggle(u.name);
                                }}
                                className="rounded p-0.5 text-[var(--sd-quiet)] hover:text-[var(--sd-ink)]"
                              >
                                {collapsed.has(u.name) ? <ChevronRight className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                              </button>
                            ) : (
                              <span className="w-[22px]" />
                            )}
                            <span className={cn("text-[var(--sd-ink)]", group ? "font-semibold" : "font-medium")}>{u.name}</span>
                            {linkProblems.has(u.name) && (
                              <span
                                data-testid={`link-warning-${u.name}`}
                                title={linkProblems.get(u.name)!.join("; ")}
                                aria-label={`Link problem: ${linkProblems.get(u.name)!.join("; ")}`}
                                className="text-[var(--sd-sev-high)]"
                              >
                                <TriangleAlert className="h-3.5 w-3.5" />
                              </span>
                            )}
                          </div>
                        </td>
                        <td className={cn(TD, "text-[var(--sd-muted)]")}>{u.unit_type}</td>
                        <td className={TDR}>
                          <div className="flex flex-col items-end gap-1">
                            {ha(u.area_ha)}
                            <span className="block h-1 w-14 overflow-hidden rounded-full bg-[var(--sd-bg-soft)]">
                              <span
                                className="block h-full rounded-full"
                                style={{ width: `${((u.area_ha || 0) / maxArea) * 100}%`, background: accent }}
                              />
                            </span>
                          </div>
                        </td>
                        {usesCycles && (
                        <td className={TD}>
                          {(u.cycles?.length ?? 0) > 0 || u.current_cycle ? (
                            <>
                              {byScope<CycleLine>(u.cycles?.length ? u.cycles : [{ name: u.current_cycle!, variety: u.variety, field_crop: u.field_crop, sub_crop: u.sub_crop, item: u.item, current_stage: u.current_stage }], scope).map((c) => (
                                <div key={c.name} data-testid={`block-cycle-${c.name}`} className="mb-1 last:mb-0">
                                  <div className="text-[var(--sd-ink)]">{hasFieldCrops(crop) && c.field_crop ? cropLabel(c.field_crop, c.variety, null, c.sub_crop) : c.variety || c.item || c.name}</div>
                                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--sd-quiet)]">
                                    {c.variety && c.item ? <span>{c.item} ·</span> : null}
                                    <span>{c.name}</span>
                                    <StageChip stage={c.current_stage} accent={accent} />
                                  </div>
                                </div>
                              ))}
                              {flags.map((f) => (
                                <div key={f} data-testid={`block-flag-${u.name}`} className="text-[11px] text-[var(--sd-sev-high)]">{f}</div>
                              ))}
                            </>
                          ) : (
                            <span className="text-[var(--sd-quiet)]">—</span>
                          )}
                          {addable && !group && (
                            <button
                              type="button"
                              aria-label={`${hasNewCycleTab(crop) ? "Add crop cycle" : "Add existing cycle"} to ${u.name}`}
                              className="mt-1 block text-[11.5px] font-medium text-[var(--sd-muted)] underline-offset-2 hover:text-[var(--sd-ink)] hover:underline"
                              onClick={(e) => {
                                e.stopPropagation();
                                setAdding({ unit: u.name });
                              }}
                            >
                              + {hasNewCycleTab(crop) ? "Add crop cycle" : "Add existing cycle"}
                            </button>
                          )}
                        </td>
                        )}
                        <td className={TD}>
                          <StatusPill status={u.status} clearedOn={u.cleared_on} />
                        </td>
                        <td className={cn(TDR, s?.tasks_open ? "text-[var(--sd-ink)]" : "text-[var(--sd-quiet)]")}>
                          {s ? qty(s.tasks_open) : "—"}
                        </td>
                        <td className={TDR}>{s ? qty(s.harvest_qty_season) : "—"}</td>
                        {showDryMatter && (
                          <td className={TDR}>
                            {dm ? (
                              <span data-testid={`block-dm-${u.name}`} className="inline-flex flex-col items-end gap-0.5">
                                <span className="tabular-nums text-[var(--sd-ink)]">{dm.pct.toFixed(1)}%</span>
                                <span
                                  className={cn(
                                    "rounded-full px-2 py-0.5 text-[10.5px] font-medium",
                                    dm.ready ? "bg-[var(--sd-alert-ok)] text-[var(--sd-sev-moderate)]" : "bg-[var(--sd-alert-warn)] text-[var(--sd-sev-high)]",
                                  )}
                                >
                                  {dm.ready ? "Ready to pick" : "Not yet"}
                                </span>
                              </span>
                            ) : (
                              <span className="text-[var(--sd-quiet)]">—</span>
                            )}
                          </td>
                        )}
                        {showReplaced && <td className={TDR}>{u.plants_replaced ? qty(u.plants_replaced) : "—"}</td>}
                        <td className={cn(TD, "tabular-nums text-[var(--sd-muted)]")}>{u.cost_center || "—"}</td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </ScrollTable>
        )}
      </Panel>

      {open && (
        <UnitDrawer
          name={open}
          unitLabel={crop.unit_label}
          stats={stats.get(open)}
          uom={crop.yield_uom}
          usesCycles={usesCycles}
          accent={accent}
          cropName={crop.name}
          withCrops={hasFieldCrops(crop)}
          onClear={usesCycles && canManageCycles(crop) && !(units ?? []).find((x) => x.name === open)?.is_group ? () => { setClearing(open); setOpen(null); } : undefined}
          onAddCycle={addable ? () => { setAdding({ unit: open }); setOpen(null); } : undefined}
          onSplit={canManageCycles(crop) ? () => { setChanging({ unit: open, kind: "split" }); setOpen(null); } : undefined}
          onMerge={canManageCycles(crop) ? () => { setChanging({ unit: open, kind: "merge" }); setOpen(null); } : undefined}
          onRecordHarvest={
            usesCycles && !(units ?? []).find((x) => x.name === open)?.is_group && !!(units ?? []).find((x) => x.name === open)?.current_cycle
              ? () => { setHarvesting({ unit: open }); setOpen(null); }
              : undefined
          }
          onClose={() => setOpen(null)}
        />
      )}

      {changing?.kind === "split" && (
        <SplitUnitDialog unit={changing.unit} unitLabel={crop.unit_label} isManager={!!crop.boot.is_manager} onClose={() => setChanging(null)} onDone={() => void load()} />
      )}
      {changing?.kind === "merge" && (
        <MergeUnitsDialog unit={changing.unit} unitLabel={crop.unit_label} isManager={!!crop.boot.is_manager} onClose={() => setChanging(null)} onDone={() => void load()} />
      )}
      {usesCycles && <HarvestsPanel key={harvestsKey} className="mt-4" crop={crop.name} />}

      {harvesting && (
        <RecordHarvestDialog
          crop={crop.name}
          defaultBlock={harvesting.unit}
          onClose={() => setHarvesting(null)}
          onSaved={() => {
            setHarvestsKey((k) => k + 1);
            void load();
          }}
        />
      )}

      {clearing && <ClearBlockDialog unit={clearing} isManager={!!crop.boot.is_manager} onClose={() => setClearing(null)} onDone={() => void load()} />}

      {addable && (
        <AddCycleDialog crop={crop} units={units ?? []} defaultUnit={adding?.unit} open={!!adding} onOpenChange={(o) => !o && setAdding(null)} onSaved={() => void load()} />
      )}
    </PageShell>
  );
}
