import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { protocolDiff, recalculateProtocol, type ProtocolDiff } from "@/lib/record-api";
import { announceChanged } from "@/lib/open-record";

const show = (v: unknown) =>
  v === null || v === undefined || v === "" ? "empty" : typeof v === "number" ? String(Math.round(v * 1000) / 1000) : String(v);

/**
 * "Out of date": the stored derived values differ from what the code now computes. Read-only check on open;
 * Recalculate applies it on purpose (the same call the desk form's button makes).
 */
export function ProtocolStale({ name, modified, canWrite, onRecalculated }: { name: string; modified: string | undefined; canWrite: boolean; onRecalculated: () => void }) {
  const toast = useToast();
  const [diff, setDiff] = useState<ProtocolDiff | null>(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    setAsking(false);
    void protocolDiff(name).then((r) => {
      if (live) setDiff(r.ok ? r.data : null);
    });
    return () => {
      live = false;
    };
  }, [name, modified]);

  if (!diff || (!diff.changes.length && !diff.error)) return null;

  async function run() {
    setBusy(true);
    const r = await recalculateProtocol(name);
    setBusy(false);
    if (!r.ok) {
      toast(r.error, "error");
      return;
    }
    toast(`Recalculated. Status: ${r.data?.status ?? "unchanged"}.`);
    setAsking(false);
    announceChanged("Crop Protocol", name);
    onRecalculated();
  }

  return (
    <div role="alert" data-testid="protocol-stale" className="rounded-[var(--sd-radius-md,12px)] bg-orange-50 px-4 py-3 text-[12.5px] text-orange-900">
      <div className="flex items-start gap-2">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
        <div className="min-w-0 flex-1">
          <b>Out of date.</b>{" "}
          {diff.error ? (
            <>It cannot be recalculated: {diff.error}</>
          ) : (
            <>
              A recalculation would change:
              <ul className="mt-1 space-y-0.5">
                {diff.changes.map((c) => (
                  <li key={c.fieldname}>
                    <span className="font-medium">{c.label}</span>: {show(c.stored)} → {show(c.computed)}
                  </li>
                ))}
              </ul>
            </>
          )}
          {asking && (
            <p className="mt-2">Recalculate the derived values? If the result differs from the approved version, the status goes back to Draft.</p>
          )}
        </div>
        {!diff.error && canWrite && (
          <div className="flex shrink-0 gap-2">
            {asking ? (
              <>
                <Button size="sm" onClick={() => void run()} disabled={busy}>{busy ? "Working…" : "Yes, recalculate"}</Button>
                <Button size="sm" variant="ghost" onClick={() => setAsking(false)} disabled={busy}>Not now</Button>
              </>
            ) : (
              <Button size="sm" onClick={() => setAsking(true)}>Recalculate</Button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
