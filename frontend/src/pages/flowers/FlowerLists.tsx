import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { firstLoad, TableRowsSkeleton } from "@/components/Loading";
import { PageShell } from "@/components/PageShell";
import { RefreshButton } from "@/components/RefreshButton";
import { ScrollTable, STICKY_HEAD } from "@/components/ScrollTable";
import { SearchInput } from "@/components/SearchInput";
import { useToast } from "@/components/Toast";
import { FarmBlockFilter } from "@/components/flowers/FarmBlockFilter";
import { EmptyNote, Panel } from "@/components/overview/Panel";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentCrop } from "@/lib/crops";
import { isError } from "@/lib/frappe";
import { useFarmBlockFilter } from "@/lib/use-farm-block-filter";
import { classicList, getList, itemNames, outOfDateProtocols, type Row, type StaleProtocol } from "@/lib/flowers-api";
import { RecordLink, rowOpens } from "@/components/flowers/record/RecordLink";
import { useRecordChanged } from "@/lib/open-record";
import { ClassicLink } from "./ClassicLink";

interface Column {
  key: string;
  label: string;
  num?: boolean;
  fmt?: (v: unknown, row: Row) => React.ReactNode;
}

interface ListConfig {
  title: string;
  doctype: string;
  description: string;
  fields: string[];
  columns: Column[];
  filters?: unknown;
  order_by?: string;
  /** Where "Classic view" goes; defaults to the doctype's desk list. */
  classic?: string;
  /** The row's name column is a link to the classic form. */
  link?: boolean;
  /** Columns holding item codes: shown by item_name, the code kept in the tooltip. */
  itemColumns?: string[];
  /** Flag rows whose stored derived values differ from a recompute (Crop Protocols). */
  staleCheck?: boolean;
  /** The Farm / Block filter applies to this list through these link fields; none = no filter shown. */
  farmField?: string;
  blockField?: string;
}

const num = (v: unknown) => (v == null || v === "" ? "—" : Number(v).toLocaleString("en-US", { maximumFractionDigits: 1 }));
const text = (v: unknown) => (v == null || v === "" ? "—" : String(v));

function FlowerList({ cfg }: { cfg: ListConfig }) {
  const crop = useCurrentCrop();
  const toast = useToast();
  const [rows, setRows] = useState<Row[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [q, setQ] = useState("");
  const [names, setNames] = useState<Record<string, string>>({});
  const [stale, setStale] = useState<Record<string, StaleProtocol>>({});
  const [open, setOpen] = useState<string | null>(null);
  const { farm, block } = useFarmBlockFilter();

  const load = useCallback(async () => {
    setLoading(true);
    const filters = [
      ...(Array.isArray(cfg.filters) ? (cfg.filters as unknown[]) : []),
      ...(cfg.farmField && farm ? [[cfg.doctype, cfg.farmField, "=", farm]] : []),
      ...(cfg.blockField && block ? [[cfg.doctype, cfg.blockField, "=", block]] : []),
    ];
    const r = await getList(cfg.doctype, cfg.fields, { filters: filters.length ? filters : undefined, order_by: cfg.order_by });
    if (isError(r)) {
      setLoading(false);
      toast(r.error, "error");
      return;
    }
    const codes = [...new Set((cfg.itemColumns ?? []).flatMap((k) => r.rows.map((x) => String(x[k] ?? ""))).filter(Boolean))];
    setNames(await itemNames(codes));
    if (cfg.staleCheck) {
      const s = await outOfDateProtocols();
      setStale(isError(s) ? {} : Object.fromEntries(s.rows.map((x) => [x.name, x])));
    }
    setLoading(false);
    setRows(r.rows);
  }, [cfg, toast, farm, block]);

  useEffect(() => {
    void load();
  }, [load]);
  // The modal saved or ran something: refresh the rows under it.
  useRecordChanged(useCallback((dt: string) => { if (dt === cfg.doctype) void load(); }, [cfg.doctype, load]));

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!needle) return rows ?? [];
    return (rows ?? []).filter((r) => Object.values(r).some((v) => String(v ?? "").toLowerCase().includes(needle)));
  }, [rows, q]);
  const waiting = firstLoad(loading, !!rows);

  return (
    <PageShell
      title={cfg.title}
      eyebrow={crop.name}
      description={cfg.description}
      actions={
        <>
          {cfg.farmField && <FarmBlockFilter farmOnly={!cfg.blockField} />}
          <SearchInput value={q} onChange={setQ} placeholder={`Search ${cfg.title.toLowerCase()}`} className="w-56" />
          <ClassicLink href={cfg.classic ?? classicList(cfg.doctype)} />
          <RefreshButton onClick={() => void load()} loading={loading} label={cfg.title.toLowerCase()} />
        </>
      }
    >
      <Panel title={cfg.title} hint={rows ? `${shown.length} of ${rows.length}` : undefined}>
        {waiting ? (
          <Table><TableBody><TableRowsSkeleton rows={6} cols={cfg.columns.length} /></TableBody></Table>
        ) : shown.length === 0 ? (
          <EmptyNote>{rows?.length ? "Nothing matches the search." : `No ${cfg.title.toLowerCase()} yet.`}</EmptyNote>
        ) : (
          <ScrollTable tall>
            <Table>
              <TableHeader>
                <TableRow>
                  {cfg.columns.map((c) => (
                    <TableHead key={c.key} className={`${STICKY_HEAD} ${c.num ? "text-right" : ""}`}>{c.label}</TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {shown.map((r) => (
                  <Fragment key={String(r.name)}>
                  <TableRow {...rowOpens(cfg.doctype, String(r.name))}>
                    {cfg.columns.map((c, i) => {
                      const v = r[c.key];
                      const isItem = cfg.itemColumns?.includes(c.key) && v;
                      const cell = isItem ? (
                        <span title={`Item ${String(v)}`}>{names[String(v)] || String(v)}</span>
                      ) : c.fmt ? c.fmt(v, r) : c.num ? num(v) : text(v);
                      return (
                        <TableCell key={c.key} className={c.num ? "text-right tabular-nums" : ""}>
                          {i === 0 && cfg.link !== false ? (
                            <RecordLink doctype={cfg.doctype} name={String(r.name)}>
                              {cell}
                            </RecordLink>
                          ) : (
                            cell
                          )}
                          {i === 0 && stale[String(r.name)] ? (
                            <button
                              type="button"
                              className="ml-2 rounded bg-orange-100 px-1.5 py-0.5 text-[11px] font-medium text-orange-800"
                              onClick={() => setOpen(open === String(r.name) ? null : String(r.name))}
                              title="Stored derived values differ from a recalculation"
                            >
                              Out of date
                            </button>
                          ) : null}
                        </TableCell>
                      );
                    })}
                  </TableRow>
                  {open === String(r.name) && stale[String(r.name)] ? (
                    <TableRow>
                      <TableCell colSpan={cfg.columns.length} className="bg-orange-50 text-xs">
                        {stale[String(r.name)].error ? (
                          <div>Cannot be recalculated: {stale[String(r.name)].error}</div>
                        ) : (
                          <ul className="space-y-0.5">
                            {stale[String(r.name)].changes.map((c) => (
                              <li key={c.fieldname}>
                                <span className="font-medium">{c.label}</span>: {text(c.stored)} → {typeof c.computed === "number" ? num(c.computed) : text(c.computed)}
                              </li>
                            ))}
                          </ul>
                        )}
                        <div className="mt-1 text-[var(--sd-muted)]">Open the protocol and press Recalculate to apply.</div>
                      </TableCell>
                    </TableRow>
                  ) : null}
                  </Fragment>
                ))}
              </TableBody>
            </Table>
          </ScrollTable>
        )}
      </Panel>
    </PageShell>
  );
}

const date = (v: unknown) => (v ? String(v).slice(0, 10) : "—");

const PROTOCOLS: ListConfig = {
  title: "Crop Protocols",
  doctype: "Crop Protocol",
  description: "What a variety should produce: density, weeks to bending, flushes and stems per plant.",
  fields: ["name", "variety_item", "crop_type", "plants_per_sqm", "weeks_to_first_bending", "productive_life_weeks", "weeks_between_cuts", "total_stems_per_plant_life"],
  order_by: "name asc",
  itemColumns: ["variety_item"],
  staleCheck: true,
  farmField: "farm",
  columns: [
    { key: "name", label: "Protocol" },
    { key: "variety_item", label: "Variety" },
    { key: "crop_type", label: "Crop type" },
    { key: "plants_per_sqm", label: "Plants /m²", num: true },
    { key: "weeks_to_first_bending", label: "Weeks to 1st bend", num: true },
    { key: "productive_life_weeks", label: "Life (weeks)", num: true },
    { key: "weeks_between_cuts", label: "Weeks between cuts", num: true },
    { key: "total_stems_per_plant_life", label: "Stems /plant life", num: true },
  ],
};

const CUT_STAGES: ListConfig = {
  title: "Cut Stages",
  doctype: "Cut Stage",
  description: "Harvest cut definitions: the stage at which a stem is cut.",
  fields: ["name", "cutstage", "modified"],
  order_by: "name asc",
  columns: [
    { key: "name", label: "Cut stage" },
    { key: "cutstage", label: "Description" },
    { key: "modified", label: "Changed", fmt: date },
  ],
};

const PLAN_FORMS: ListConfig = {
  title: "Weekly Plan",
  doctype: "Production Plan Form",
  description: "The weekly production plan per greenhouse (the Production Plan Form).",
  fields: ["name", "plan_period", "greenhouse", "plan_year", "plan_week", "docstatus", "modified"],
  order_by: "plan_year desc, plan_week desc",
  columns: [
    { key: "name", label: "Plan" },
    { key: "plan_period", label: "Period" },
    { key: "greenhouse", label: "Greenhouse" },
    { key: "plan_year", label: "Year" },
    { key: "plan_week", label: "Week" },
    { key: "docstatus", label: "Status", fmt: (v) => (v === 1 ? "Submitted" : v === 2 ? "Cancelled" : "Draft") },
    { key: "modified", label: "Changed", fmt: date },
  ],
};

const HARVESTING: ListConfig = {
  title: "Harvesting",
  doctype: "Stock Entry",
  description: "Stock entries of type Harvesting: the cut coming in from the greenhouses.",
  fields: ["name", "posting_date", "stock_entry_type", "to_warehouse", "total_amount", "docstatus"],
  filters: [["Stock Entry", "stock_entry_type", "=", "Harvesting"]],
  order_by: "posting_date desc, creation desc",
  classic: "/desk/stock-entry?stock_entry_type=Harvesting",
  columns: [
    { key: "name", label: "Entry" },
    { key: "posting_date", label: "Date", fmt: date },
    { key: "to_warehouse", label: "To warehouse" },
    { key: "total_amount", label: "Amount", num: true },
    { key: "docstatus", label: "Status", fmt: (v) => (v === 1 ? "Submitted" : v === 2 ? "Cancelled" : "Draft") },
  ],
};

const PLANTING_CALENDARS: ListConfig = {
  title: "Planting Calendars",
  doctype: "Planting Calendar",
  description: "Each planting calendar puts one variety into the beds of one block, with its planned and actual dates.",
  fields: ["name", "variety", "block", "farm", "calendar_status", "workflow_state", "planting_date", "actual_planting_date", "beds", "plants", "net_area_sqm", "expected_stems_life"],
  order_by: "planting_date desc",
  itemColumns: ["variety"],
  farmField: "farm",
  blockField: "block",
  columns: [
    { key: "name", label: "Calendar" },
    { key: "variety", label: "Variety" },
    { key: "block", label: "Block" },
    { key: "farm", label: "Farm" },
    { key: "workflow_state", label: "Approval" },
    { key: "calendar_status", label: "Status" },
    { key: "planting_date", label: "Planting", fmt: date },
    { key: "actual_planting_date", label: "Planted", fmt: date },
    { key: "beds", label: "Beds", num: true },
    { key: "plants", label: "Plants", num: true },
    { key: "net_area_sqm", label: "Net m²", num: true },
    { key: "expected_stems_life", label: "Stems over life", num: true },
  ],
};

const PROTOCOL_VERSIONS: ListConfig = {
  title: "Protocol Versions",
  doctype: "Crop Protocol Version",
  description: "Every approved snapshot of a crop protocol; the current one is what plans and cycles run on.",
  fields: ["name", "variety", "farm", "version", "version_status", "workflow_state", "is_current", "effective_from", "plants_per_sqm_net", "total_weeks_in_ground", "total_stems_per_plant_life"],
  order_by: "modified desc",
  itemColumns: ["variety"],
  farmField: "farm",
  columns: [
    { key: "name", label: "Version" },
    { key: "variety", label: "Variety" },
    { key: "farm", label: "Farm" },
    { key: "version", label: "No.", num: true },
    { key: "version_status", label: "Status" },
    { key: "is_current", label: "Current", fmt: (v) => (v ? "Yes" : "") },
    { key: "effective_from", label: "From", fmt: date },
    { key: "plants_per_sqm_net", label: "Plants /m²", num: true },
    { key: "total_weeks_in_ground", label: "Weeks in ground", num: true },
    { key: "total_stems_per_plant_life", label: "Stems /plant life", num: true },
  ],
};

const BED_WORK_ORDERS: ListConfig = {
  title: "Bed Work Orders",
  doctype: "Bed Work Order",
  description: "Uprooting and replanting jobs over a run of beds, with the progress logged against each.",
  fields: ["name", "work_type", "crop_cycle", "block", "farm", "from_bed", "to_bed", "total_beds", "beds_done", "pct_complete", "status"],
  order_by: "modified desc",
  farmField: "farm",
  blockField: "block",
  columns: [
    { key: "name", label: "Job" },
    { key: "work_type", label: "Work" },
    { key: "crop_cycle", label: "Crop cycle" },
    { key: "block", label: "Block" },
    { key: "farm", label: "Farm" },
    { key: "from_bed", label: "From bed", num: true },
    { key: "to_bed", label: "To bed", num: true },
    { key: "total_beds", label: "Beds", num: true },
    { key: "beds_done", label: "Done", num: true },
    { key: "pct_complete", label: "Complete %", num: true },
    { key: "status", label: "Status" },
  ],
};

const BLOCK_CHANGES: ListConfig = {
  title: "Block Changes",
  doctype: "Block Change Request",
  description: "Requests to split a block or recombine blocks: justified, approved by a manager, then executed.",
  fields: ["name", "request_type", "farm", "effective_date", "source_area_ha", "result_area_ha", "status"],
  order_by: "modified desc",
  farmField: "farm",
  columns: [
    { key: "name", label: "Request" },
    { key: "request_type", label: "Type" },
    { key: "farm", label: "Farm" },
    { key: "effective_date", label: "Effective", fmt: date },
    { key: "source_area_ha", label: "From (ha)", num: true },
    { key: "result_area_ha", label: "To (ha)", num: true },
    { key: "status", label: "Status" },
  ],
};

export const PlantingCalendars = () => <FlowerList cfg={PLANTING_CALENDARS} />;
export const ProtocolVersions = () => <FlowerList cfg={PROTOCOL_VERSIONS} />;
export const Protocols = () => <FlowerList cfg={PROTOCOLS} />;
export const CutStages = () => <FlowerList cfg={CUT_STAGES} />;
export const PlanForm = () => <FlowerList cfg={PLAN_FORMS} />;
export const Harvesting = () => <FlowerList cfg={HARVESTING} />;
export const BedWorkOrders = () => <FlowerList cfg={BED_WORK_ORDERS} />;
export const BlockChanges = () => <FlowerList cfg={BLOCK_CHANGES} />;
