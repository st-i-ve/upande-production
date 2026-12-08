import { useCallback, useEffect, useMemo, useState } from "react";
import { Lock, LockOpen } from "lucide-react";
import { FilterSelect } from "@/components/FilterSelect";
import { RowsSkeleton } from "@/components/Loading";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Picker } from "@/components/ui/picker";
import { forecastReview, saveForecastWeeks, setForecastLock, type ForecastWeekRow, type ReviewForecast } from "@/lib/forecast-api";
import { isError } from "@/lib/frappe";
import { qty } from "@/lib/format";

type Draft = Pick<ForecastWeekRow, "week_start" | "overridden" | "override_qty" | "note">;

/** The figure a week counts as: the override when set, else the generated figure (a hand-typed forecast: its figure). */
export function effective(w: Pick<ForecastWeekRow, "overridden" | "override_qty" | "generated_qty" | "expected_qty">, source?: string | null): number {
  if (w.overridden) return Number(w.override_qty) || 0;
  return source === "Model" ? Number(w.generated_qty) || 0 : Number(w.expected_qty) || 0;
}

const label = (f: ReviewForecast) => [f.unit, f.season, f.field_crop, f.method || f.source].filter(Boolean).join(" · ");

/**
 * Review a section's forecasts week by week: the generated figure, an override with a note, and Lock / Unlock (a
 * locked forecast is never regenerated). Keeps the page's farm and block filters. Managers edit; others read.
 */
export function ForecastReviewModal({
  crop,
  farm: farm0 = "",
  block: block0 = "",
  farms = [],
  blocks = [],
  unitLabel = "Block",
  onClose,
  onChanged,
}: {
  crop: string;
  farm?: string;
  block?: string;
  farms?: string[];
  /** [{unit, farm}] for the block filter. */
  blocks?: { unit: string; farm?: string | null }[];
  unitLabel?: string;
  onClose: () => void;
  onChanged?: () => void;
}) {
  const toast = useToast();
  const [farm, setFarm] = useState(farm0);
  const [block, setBlock] = useState(block0);
  const [rows, setRows] = useState<ReviewForecast[] | null>(null);
  const [canEdit, setCanEdit] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [picked, setPicked] = useState("");
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setRows(null);
    const r = await forecastReview(crop, farm, block);
    if (isError(r)) {
      setFailure(r.error);
      setRows([]);
      return;
    }
    setFailure(null);
    setRows(r.forecasts);
    setCanEdit(!!r.can_edit);
    setPicked((cur) => (r.forecasts.some((f) => f.name === cur) ? cur : r.forecasts[0]?.name ?? ""));
  }, [crop, farm, block]);

  useEffect(() => {
    void load();
  }, [load]);

  const current = useMemo(() => rows?.find((f) => f.name === picked) ?? null, [rows, picked]);
  useEffect(() => {
    setDrafts(Object.fromEntries((current?.weeks ?? []).map((w) => [w.week_start, { week_start: w.week_start, overridden: w.overridden, override_qty: w.override_qty, note: w.note }])));
  }, [current]);

  const blockOptions = blocks.filter((b) => !farm || b.farm === farm).map((b) => b.unit);
  const editable = canEdit && !!current && !current.locked;
  const dirty = !!current && current.weeks.some((w) => {
    const d = drafts[w.week_start];
    return d && (d.overridden !== w.overridden || Number(d.override_qty) !== w.override_qty || (d.note ?? "") !== (w.note ?? ""));
  });

  const set = (ws: string, patch: Partial<Draft>) => setDrafts((cur) => ({ ...cur, [ws]: { ...cur[ws], ...patch } }));

  async function save() {
    if (!current) return;
    setBusy(true);
    const r = await saveForecastWeeks(current.name, Object.values(drafts).map((d) => ({ ...d, override_qty: Number(d.override_qty) || 0 })));
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    toast("Forecast saved", "ok");
    await load();
    onChanged?.();
  }

  async function lock(on: boolean) {
    if (!current) return;
    setBusy(true);
    const r = await setForecastLock(current.name, on);
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    await load();
    onChanged?.();
  }

  const total = current ? current.weeks.reduce((n, w) => n + effective({ ...w, ...drafts[w.week_start] }, current.source), 0) : 0;

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-3xl" aria-describedby="forecast-review-desc">
        <DialogHeader>
          <DialogTitle>Review the forecast</DialogTitle>
          <DialogDescription id="forecast-review-desc">
            The generated figure per week, with an override and a note where you know better. A locked forecast is never regenerated.
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-wrap items-center gap-2">
          <FilterSelect label="Farm" value={farm} onChange={(v) => { setFarm(v); setBlock(""); }} options={farms} allLabel="All farms" />
          <FilterSelect label={unitLabel} value={block} onChange={setBlock} options={blockOptions} allLabel={`All ${unitLabel.toLowerCase()}s`} />
          {rows && rows.length > 0 && (
            <Picker id="forecast-pick" label="Forecast" value={picked} onChange={setPicked} options={rows.map((f) => ({ value: f.name, label: label(f) }))} className="min-w-[260px]" />
          )}
        </div>

        {failure && <p role="alert" className="text-[13px] text-[var(--sd-sev-high)]">{failure}</p>}
        {!rows ? (
          <RowsSkeleton rows={5} />
        ) : !current ? (
          <p className="py-6 text-center text-[13px] text-[var(--sd-muted)]">No forecasts for this {farm || block ? "selection" : "section"} yet. Regenerate to make them.</p>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12.5px] text-[var(--sd-muted)]">
              <span>Method: <b className="text-[var(--sd-ink)]">{current.method || current.source || "—"}</b></span>
              <span>Total: <b className="tabular-nums text-[var(--sd-ink)]" data-testid="review-total">{qty(total)} {current.uom ?? ""}</b></span>
              {current.locked ? <span className="inline-flex items-center gap-1 text-[var(--sd-ink)]"><Lock className="h-3.5 w-3.5" /> Locked</span> : null}
              {current.basis && <span className="basis-full text-[11.5px]">{current.basis}</span>}
            </div>
            <div className="max-h-[50vh] overflow-y-auto">
              <table className="w-full text-[13px]" aria-label="Forecast weeks">
                <thead>
                  <tr className="border-b border-[var(--sd-line)] text-left text-[11.5px] uppercase tracking-wide text-[var(--sd-quiet)]">
                    <th className="px-2 py-1.5 font-medium">Week</th>
                    <th className="px-2 py-1.5 text-right font-medium">Generated</th>
                    <th className="px-2 py-1.5 font-medium">Override</th>
                    <th className="px-2 py-1.5 font-medium">Note</th>
                    <th className="px-2 py-1.5 text-right font-medium">Counts as</th>
                  </tr>
                </thead>
                <tbody>
                  {current.weeks.map((w) => {
                    const d = drafts[w.week_start] ?? w;
                    return (
                      <tr key={w.week_start} className="border-b border-[var(--sd-line)]">
                        <td className="px-2 py-1.5 whitespace-nowrap">{w.week_start}{w.iso_week ? <span className="ml-1 text-[var(--sd-quiet)]">W{w.iso_week}</span> : null}</td>
                        <td className="px-2 py-1.5 text-right tabular-nums">{current.source === "Model" ? qty(w.generated_qty) : "—"}</td>
                        <td className="px-2 py-1.5">
                          <div className="flex items-center gap-1.5">
                            <input
                              type="checkbox"
                              aria-label={`Override ${w.week_start}`}
                              checked={!!d.overridden}
                              disabled={!editable || busy}
                              onChange={(e) => set(w.week_start, { overridden: e.target.checked ? 1 : 0, override_qty: e.target.checked ? (d.override_qty || w.expected_qty) : 0 })}
                              className="h-4 w-4 accent-[var(--sd-ink)]"
                            />
                            <Input
                              aria-label={`Override quantity ${w.week_start}`}
                              value={d.overridden ? String(d.override_qty ?? "") : ""}
                              disabled={!editable || busy || !d.overridden}
                              inputMode="decimal"
                              className="h-8 w-28 tabular-nums"
                              onChange={(e) => set(w.week_start, { override_qty: e.target.value as unknown as number })}
                            />
                          </div>
                        </td>
                        <td className="px-2 py-1.5">
                          <Input aria-label={`Note ${w.week_start}`} value={d.note ?? ""} disabled={!editable || busy} className="h-8" onChange={(e) => set(w.week_start, { note: e.target.value })} />
                        </td>
                        <td className="px-2 py-1.5 text-right tabular-nums">{qty(effective({ ...w, ...d, override_qty: Number(d.override_qty) || 0 }, current.source))}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {canEdit && (
              <div className="flex items-center justify-end gap-2">
                <Button variant="outline" size="sm" disabled={busy} onClick={() => void lock(!current.locked)}>
                  {current.locked ? <><LockOpen className="h-4 w-4" /> Unlock</> : <><Lock className="h-4 w-4" /> Lock</>}
                </Button>
                <Button size="sm" disabled={busy || !dirty || !!current.locked} onClick={() => void save()}>Save</Button>
              </div>
            )}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
