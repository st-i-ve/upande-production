/**
 * A typed season total beside the recorded picks, per unit and season. The picks are what every number uses;
 * the typed total is the fallback for a season with no picks, and a difference past the tolerance is flagged.
 */
import { useEffect, useState } from "react";
import { BODY_ROW, TD, TDR, TH, THEAD_ROW, THR } from "@/components/blocks/tableStyles";
import { Chip, EmptyNote, SectionCard, pct1, signedTonnes, tonnes } from "@/components/forecast/forecast-ui";
import { TogglePill } from "@/components/TogglePill";
import { seasonDiscrepancies, type SeasonTotalRow, type SeasonTotals } from "@/lib/api";
import { isError } from "@/lib/frappe";
import { qty } from "@/lib/format";
import { cn } from "@/lib/utils";

/** The row's chip: differs (flagged), matches, typed only (no picks: the typed total is used). */
export function seasonState(r: SeasonTotalRow): { label: string; kind: "warn" | "good" | "" } {
  if (r.used_basis !== "picks") return { label: "Typed only", kind: "" };
  return r.flagged ? { label: "Differs", kind: "warn" } : { label: "Matches", kind: "good" };
}

function sources(r: SeasonTotalRow): string {
  return r.typed_sources.map((s) => `${s.source}${s.record ? ` (${s.record})` : ""}`).join(", ");
}

export function SeasonTotalsTable({ rows, showUnit = false, unitLabel = "Unit" }: {
  rows: SeasonTotalRow[];
  showUnit?: boolean;
  unitLabel?: string;
}) {
  return (
    <div className="overflow-auto">
      <table className="w-full min-w-[520px] text-[13px]" data-testid="season-totals-table">
        <thead>
          <tr className={THEAD_ROW}>
            {showUnit && <th className={TH}>{unitLabel}</th>}
            <th className={TH}>Season</th>
            <th className={THR}>Typed</th>
            <th className={THR}>Recorded picks</th>
            <th className={THR}>Difference</th>
            <th className={TH} />
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const st = seasonState(r);
            return (
              <tr key={`${r.unit}|${r.year}|${r.season_part}`} className={BODY_ROW}>
                {showUnit && (
                  <td className={TD}>
                    <div className="font-medium text-[var(--sd-ink)]">{r.unit_name}</div>
                    {r.status === "Retired" && <div className="text-[11px] text-[var(--sd-quiet)]">Retired</div>}
                  </td>
                )}
                <td className={TD}>{r.season}</td>
                <td className={TDR} title={sources(r)}>
                  {tonnes(r.typed_kg)}
                  <div className="text-[11px] text-[var(--sd-quiet)]">{r.typed_sources.map((s) => s.source).join(", ")}</div>
                </td>
                <td className={TDR}>
                  {r.picks ? tonnes(r.picks_kg) : "—"}
                  {r.picks > 0 && (
                    <div className="text-[11px] text-[var(--sd-quiet)]">
                      {qty(r.picks)} {r.picks === 1 ? "pick" : "picks"}
                      {r.mis_keyed_kg > 0 && ` · ${tonnes(r.mis_keyed_kg)} keyed as several days`}
                    </div>
                  )}
                </td>
                <td className={TDR}>
                  {r.diff_kg == null ? "—" : signedTonnes(r.diff_kg)}
                  {r.diff_pct != null && <div className="text-[11px] text-[var(--sd-quiet)]">{r.diff_pct > 0 ? "+" : ""}{pct1(r.diff_pct)}</div>}
                </td>
                <td className={TD}>
                  <Chip kind={st.kind}>{st.label}</Chip>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** The crop's units: typed totals against recorded picks, the differing ones first. */
export function SeasonDiscrepancyCard({ crop, farm, unitLabel = "Unit" }: { crop: string; farm?: string; unitLabel?: string }) {
  const [data, setData] = useState<SeasonTotals | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [all, setAll] = useState(false);

  useEffect(() => {
    let live = true;
    void seasonDiscrepancies(crop, farm || undefined).then((r) => {
      if (!live) return;
      if (isError(r)) setFailed(r.error);
      else setData(r as SeasonTotals);
    });
    return () => {
      live = false;
    };
  }, [crop, farm]);

  const compared = data?.rows.filter((r) => r.used_basis === "picks") ?? [];
  const rows = all ? data?.rows ?? [] : compared;
  return (
    <SectionCard
      testId="season-discrepancies"
      title="Typed totals against picks"
      description={
        <>
          The recorded picks are what every number uses. A season total someone typed is kept beside them, and used
          only for a season with no picks{data ? `; flagged past ${pct1(data.tolerance_pct)}` : ""}.
        </>
      }
      tools={
        data && data.typed_only > 0 ? (
          <TogglePill pressed={all} onPressedChange={() => setAll((v) => !v)}>
            {`Typed only (${qty(data.typed_only)})`}
          </TogglePill>
        ) : undefined
      }
    >
      {failed ? (
        <EmptyNote>{failed}</EmptyNote>
      ) : !data ? (
        <EmptyNote>Loading season totals…</EmptyNote>
      ) : !rows.length ? (
        <EmptyNote>
          {data.typed_only
            ? `No typed total has picks to compare with. ${qty(data.typed_only)} ${data.typed_only === 1 ? "season uses" : "seasons use"} a typed total because nothing was picked.`
            : "No season total has been typed: the numbers are the recorded picks."}
        </EmptyNote>
      ) : (
        <>
          {data.flagged > 0 && (
            <p className="mb-3 text-[13px] text-[var(--sd-text)]">
              <Chip kind="warn">{qty(data.flagged)} differ</Chip>{" "}
              <span className="text-[var(--sd-quiet)]">typed and picked totals disagree by more than {pct1(data.tolerance_pct)}.</span>
            </p>
          )}
          <SeasonTotalsTable rows={rows} showUnit unitLabel={unitLabel} />
        </>
      )}
    </SectionCard>
  );
}
