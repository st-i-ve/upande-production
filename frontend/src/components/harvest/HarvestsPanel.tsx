import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import { FilterSelect } from "@/components/FilterSelect";
import { RowsSkeleton } from "@/components/Loading";
import { ToolbarButton } from "@/components/ToolbarButton";
import { useToast } from "@/components/Toast";
import { Panel, EmptyNote } from "@/components/overview/Panel";
import { BODY_ROW, TD, TDR, TH, THEAD_ROW, THR } from "@/components/blocks/tableStyles";
import { RecordLink } from "@/components/flowers/record/RecordLink";
import { RecordHarvestDialog } from "@/components/harvest/RecordHarvestDialog";
import { entryOptions, harvestWhat, listHarvests, type EntryOptions, type HarvestList } from "@/lib/harvest-api";
import { isError } from "@/lib/frappe";
import { qty, shortDate } from "@/lib/format";

/**
 * The section's recent harvests (the last 30 days), entered or scanned, narrowed by farm and block, with the
 * Record harvest dialog. A row opens the batch in the app's own record modal (Cancel harvest is there).
 */
export function HarvestsPanel({ crop, className }: { crop: string; className?: string }) {
  const toast = useToast();
  const [farm, setFarm] = useState("");
  const [block, setBlock] = useState("");
  const [data, setData] = useState<HarvestList | null>(null);
  const [recording, setRecording] = useState(false);
  const [opts, setOpts] = useState<EntryOptions | null>(null);

  useEffect(() => {
    let live = true;
    void entryOptions(crop).then((r) => live && !isError(r) && setOpts(r as EntryOptions));
    return () => {
      live = false;
    };
  }, [crop]);

  const load = useCallback(async () => {
    const r = await listHarvests(crop, farm || undefined, block || undefined);
    if (isError(r)) {
      toast(r.error, "error");
      setData({ rows: [], totals: [], from_date: "", to_date: "", scanning: false });
      return;
    }
    setData(r as HarvestList);
  }, [crop, farm, block, toast]);

  useEffect(() => {
    void load();
  }, [load]);

  // The filters offer the farms and blocks that can be harvested (a running cycle), plus any block already listed.
  const farms = useMemo(() => (opts?.farms ?? []).map((f) => ({ value: f.name, label: f.label })), [opts]);
  const blocks = useMemo(() => {
    const names = (opts?.blocks ?? []).filter((b) => !farm || b.farm === farm).map((b) => b.name);
    for (const r of data?.rows ?? []) if (!farm || r.farm === farm) names.push(r.unit);
    return [...new Set(names)].sort();
  }, [opts, data, farm]);

  const tools = (
    <div className="flex flex-wrap items-center gap-2">
      {farms.length > 1 && (
        <FilterSelect label="Farm" value={farm} onChange={(v) => { setFarm(v); setBlock(""); }} options={farms} allLabel="All farms" />
      )}
      <FilterSelect label="Block" value={block} onChange={setBlock} options={blocks} allLabel="All blocks" />
      <ToolbarButton onClick={() => setRecording(true)}>
        <Plus className="h-4 w-4" />
        Record harvest
      </ToolbarButton>
    </div>
  );

  return (
    <Panel
      className={className}
      title="Harvests"
      hint={data ? `${qty(data.rows.length)} in the last 30 days${data.totals.length ? ` · ${data.totals.map((t) => `${qty(t.qty)} ${t.uom ?? ""}`).join(", ")}` : ""}` : "Loading…"}
      tools={tools}
    >
      {!data ? (
        <RowsSkeleton rows={4} />
      ) : !data.rows.length ? (
        <EmptyNote>No harvest recorded{block ? ` on ${block}` : ""} in the last 30 days.</EmptyNote>
      ) : (
        <table className="w-full text-[13px]">
          <thead>
            <tr className={THEAD_ROW}>
              <th className={TH}>Date</th>
              <th className={TH}>Block</th>
              <th className={TH}>Crop</th>
              <th className={THR}>Picked</th>
              <th className={THR}>Received</th>
              <th className={TH}>Team</th>
              <th className={TH}>Recorded</th>
            </tr>
          </thead>
          <tbody>
            {data.rows.map((r) => (
              <tr key={r.name} className={BODY_ROW}>
                <td className={TD}>
                  <RecordLink doctype="Harvest Batch" name={r.name}>{shortDate(r.harvest_date)}</RecordLink>
                </td>
                <td className={TD}>{r.unit}</td>
                <td className={TD}>{r.crop_label || "—"}</td>
                <td className={TDR}>{harvestWhat(r)}</td>
                <td className={TDR}>{`${qty(r.qty)} ${r.uom ?? ""}`}</td>
                <td className={TD}>{r.team_number ? `Team ${r.team_number}` : "—"}</td>
                <td className={TD}>{r.docstatus === 1 ? (r.entry_mode === "Scan" ? "Scanned" : "Entered") : "Draft"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {recording && (
        <RecordHarvestDialog crop={crop} defaultFarm={farm} defaultBlock={block} onClose={() => setRecording(false)} onSaved={() => void load()} />
      )}
    </Panel>
  );
}
