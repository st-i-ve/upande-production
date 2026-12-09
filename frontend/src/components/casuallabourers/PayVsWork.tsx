import { useEffect, useState } from "react";
import { Info } from "lucide-react";
import { Figure, FigureRow } from "@/components/Figure";
import { RowsSkeleton } from "@/components/Loading";
import { ScrollTable } from "@/components/ScrollTable";
import { ToolbarButton } from "@/components/ToolbarButton";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatUoms, kes } from "@/lib/format";
import { isError } from "@/lib/frappe";
import { labourLabel, labourWords } from "@/lib/labour-term";
import { payVsWork, type PayRow, type PayVsWork as PayData } from "@/lib/payvswork-api";
import { cn } from "@/lib/utils";

/** "+KES 1,200" / "−KES 300" / "KES 0"; a dash when unknown. */
export function signedKes(n: number | null | undefined): string {
  if (n == null) return "—";
  if (Math.abs(n) < 0.005) return kes(0);
  return `${n > 0 ? "+" : "−"}${kes(Math.abs(n))}`;
}

/** What a difference means, in words. */
export function differenceWord(n: number | null | undefined): string {
  if (n == null) return "";
  if (Math.abs(n) < 0.005) return "matches";
  return n > 0 ? "work warrants more" : "paid above the work";
}

function EarnedCell({ r }: { r: PayRow }) {
  if (r.status === "no_work") return <span className="text-[var(--sd-quiet)]">no work recorded</span>;
  if (r.earned == null) {
    return (
      <span title={r.unpriced.length ? `No rate on: ${r.unpriced.join(", ")}` : undefined} className="rounded-full bg-[var(--sd-bg-soft)] px-2 py-0.5 text-[11.5px] text-[var(--sd-muted)]">
        no rate
      </span>
    );
  }
  return (
    <span className="flex flex-col items-end">
      <span className="tabular-nums text-[var(--sd-ink)]">{kes(r.earned)}</span>
      {r.unpriced_entries > 0 && (
        <span className="text-[11px] text-[var(--sd-quiet)]" title={`No rate on: ${r.unpriced.join(", ")}`}>
          + {r.unpriced_entries} {r.unpriced_entries === 1 ? "entry" : "entries"} with no rate
        </span>
      )}
    </span>
  );
}

const TH = "px-3 py-2.5 font-medium";

/**
 * Pay against work: for each person over the period, the work done, what that work warrants at the operations'
 * rates per unit (Settings > Activities), what Work Management paid and the difference. A view only: nothing here
 * pays anyone. Without Work Management only the earned side shows. Rows open the person's record (`onOpen`).
 */
export function PayVsWork({
  crop,
  from,
  to,
  farm = "",
  unit = "",
  tick = 0,
  onLoaded,
  onOpen,
}: {
  crop: string;
  from: string;
  to: string;
  farm?: string;
  unit?: string;
  /** Bump to read again. */
  tick?: number;
  /** The answer, so the page can offer its farms and units as filters. */
  onLoaded?: (d: PayData) => void;
  onOpen?: (r: PayRow) => void;
}) {
  const [data, setData] = useState<PayData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [again, setAgain] = useState(0);
  const words = labourWords();

  useEffect(() => {
    let live = true;
    setLoading(true);
    setError(null);
    void payVsWork(crop, from, to, farm, unit).then((r) => {
      if (!live) return;
      setLoading(false);
      if (isError(r)) {
        setError(r.error);
        return;
      }
      setData(r);
      onLoaded?.(r);
    });
    return () => {
      live = false;
    };
    // onLoaded is a callback from the page; a new identity must not read again
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [crop, from, to, farm, unit, tick, again]);

  if (error) {
    return (
      <div role="alert" className="flex flex-col items-start gap-3 text-[13px] text-[var(--sd-muted)]">
        {error}
        <ToolbarButton onClick={() => setAgain((n) => n + 1)}>Try again</ToolbarButton>
      </div>
    );
  }
  if (!data) return <RowsSkeleton rows={6} />;

  const t = data.totals;
  const paidKnown = data.paid_available;
  return (
    <div className="flex min-w-0 flex-col gap-5" data-testid="pay-vs-work" aria-busy={loading || undefined}>
      {!paidKnown && (
        <p role="status" className="flex items-start gap-2 rounded-[var(--sd-radius-toast)] bg-[var(--sd-bg-soft)] px-4 py-3 text-[13px] text-[var(--sd-muted)]">
          <Info className="mt-0.5 h-4 w-4 shrink-0" />
          <span>
            {data.paid_note || "What was paid is not available."} Showing what the work warrants only; pay itself is made in HR.
          </span>
        </p>
      )}
      <FigureRow>
        <Figure label="Earned by work" value={kes(t.earned)} hint="work done x the operation's rate" />
        <Figure label="Paid" value={paidKnown ? kes(t.paid) : "—"} hint={paidKnown ? "by Work Management" : "not available"} />
        <Figure label="Difference" value={signedKes(t.difference)} hint={t.difference == null ? "needs both sides" : differenceWord(t.difference)} />
        <Figure label="No rate" value={String(t.unpriced_entries)} hint={`of ${t.entries} entries left out of earned`} />
      </FigureRow>
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-[14px]">Pay against work</CardTitle>
          <CardDescription>
            Each {words.singular}'s approved work over the period at the rate per unit set on each activity, beside what Work Management paid for work done in the same
            period. Matched per person over the whole period, by the date the work was done. A view only: pay is made in HR.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {data.rows.length === 0 ? (
            <p className="py-6 text-center text-[13px] text-[var(--sd-muted)]">No work or pay for {words.plural} in this period.</p>
          ) : (
            <ScrollTable tall className="rounded-[var(--sd-radius-lg)] border border-[var(--sd-line)]">
              <table className="w-full min-w-[56rem] text-[13px]">
                <thead className="sticky top-0 bg-[var(--sd-card)]">
                  <tr className="border-b border-[var(--sd-line)] text-left text-[11px] uppercase tracking-[0.1em] text-[var(--sd-quiet)]">
                    <th className={TH}>{labourLabel().singular}</th>
                    <th className={`${TH} text-right`}>Days</th>
                    <th className={TH}>Work done</th>
                    <th className={`${TH} text-right`}>Earned by work</th>
                    <th className={`${TH} text-right`}>Paid</th>
                    <th className={`${TH} text-right`}>Difference</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((r) => (
                    <tr
                      key={r.employee}
                      data-testid={`pay-row-${r.employee}`}
                      className={cn("border-b border-[var(--sd-line-soft)] last:border-0", onOpen && "cursor-pointer hover:bg-[var(--sd-bg-soft)]")}
                      onClick={onOpen ? () => onOpen(r) : undefined}
                    >
                      <td className="px-3 py-2.5">
                        {onOpen ? (
                          <button type="button" className="text-left font-medium text-[var(--sd-ink)] hover:underline" onClick={(e) => (e.stopPropagation(), onOpen(r))}>
                            {r.employee_name}
                          </button>
                        ) : (
                          <span className="font-medium text-[var(--sd-ink)]">{r.employee_name}</span>
                        )}
                        <span className="block text-[11.5px] text-[var(--sd-quiet)]">{r.employee}</span>
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums">{r.days || "—"}</td>
                      <td className="px-3 py-2.5 text-[var(--sd-muted)]">{r.entries ? formatUoms(r.qty_by_uom) : "—"}</td>
                      <td className="px-3 py-2.5 text-right">
                        <EarnedCell r={r} />
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums">{paidKnown ? kes(r.paid) : "not available"}</td>
                      <td className="px-3 py-2.5 text-right">
                        <span
                          className={cn(
                            "tabular-nums",
                            r.difference != null && r.difference > 0.005 && "text-[var(--sd-data-amber,#b26a00)]",
                            r.difference != null && r.difference < -0.005 && "text-[var(--sd-data-red,#b3261e)]",
                          )}
                        >
                          {signedKes(r.difference)}
                        </span>
                        {r.difference != null && <span className="block text-[11px] text-[var(--sd-quiet)]">{differenceWord(r.difference)}</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr className="border-t border-[var(--sd-line)] font-medium text-[var(--sd-ink)]" data-testid="pay-totals">
                    <td className="px-3 py-2.5">Total · {t.people} {t.people === 1 ? words.singular : words.plural}</td>
                    <td className="px-3 py-2.5" />
                    <td className="px-3 py-2.5" />
                    <td className="px-3 py-2.5 text-right tabular-nums">{kes(t.earned)}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{paidKnown ? kes(t.paid) : "—"}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{signedKes(t.difference)}</td>
                  </tr>
                </tfoot>
              </table>
            </ScrollTable>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
