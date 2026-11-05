import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

interface Calibration {
  weeks_observed?: number;
  warning?: string;
  grade_mix?: Record<string, number>;
  implied_max_stems_per_plant_per_cut?: number;
  steady_stems_per_week?: number;
  plants?: number;
  applied?: boolean;
}

/** What "Calibrate from Actuals" found, in place of the desk's message box. */
export function CalibrationResult({ result, onDismiss }: { result: Calibration; onDismiss: () => void }) {
  const mix = Object.entries(result.grade_mix ?? {});
  return (
    <div data-testid="calibration" className={`rounded-[var(--sd-radius-md,12px)] px-4 py-3 text-[12.5px] ${result.warning ? "bg-orange-50 text-orange-900" : "bg-[var(--sd-bg-soft)] text-[var(--sd-ink)]"}`}>
      <div className="flex items-start justify-between gap-3">
        <b>Calibration from actuals</b>
        <button type="button" className="text-[12px] text-[var(--sd-quiet)] hover:underline" onClick={onDismiss}>Dismiss</button>
      </div>
      <p className="mt-1">{result.weeks_observed ?? 0} week(s) of harvest.</p>
      {result.warning && <p className="mt-1">{result.warning}</p>}
      {result.implied_max_stems_per_plant_per_cut ? (
        <p className="mt-1">
          Actuals imply a ceiling of <b>{result.implied_max_stems_per_plant_per_cut}</b> stems per plant per cut ({Number(result.steady_stems_per_week ?? 0).toLocaleString()} stems a week across {Number(result.plants ?? 0).toLocaleString()} plants).
        </p>
      ) : null}
      {mix.length ? (
        <Table className="mt-2">
          <TableHeader>
            <TableRow>
              <TableHead className="text-[11px]">Grade</TableHead>
              <TableHead className="text-right text-[11px]">Share</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {mix.map(([g, p]) => (
              <TableRow key={g}>
                <TableCell>{g} cm</TableCell>
                <TableCell className="text-right tabular-nums">{p}%</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      ) : (
        <p className="mt-1">No graded harvest found.</p>
      )}
      {result.applied && <p className="mt-1">Grade mix written back.</p>}
    </div>
  );
}
