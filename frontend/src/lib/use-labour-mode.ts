import { useEffect, useState } from "react";
import { isError } from "@/lib/frappe";
import { BUILTIN_MODE, labourModeStatus, type LabourModeStatus } from "@/lib/labourpay-api";

/**
 * The labour connection and a setter (a page that connects or disconnects updates it at once).
 * Null until the server answers; a failed read counts as built-in with Work Management not installed.
 */
export function useLabourModeState(): [LabourModeStatus | null, (next: LabourModeStatus) => void] {
  const [status, setStatus] = useState<LabourModeStatus | null>(null);
  useEffect(() => {
    let live = true;
    void labourModeStatus().then((r) => {
      if (live) setStatus(isError(r) ? BUILTIN_MODE : r);
    });
    return () => {
      live = false;
    };
  }, []);
  return [status, setStatus];
}

/** Whether labour is recorded in Work Management (`connected`), with the advice and pointer to show. */
export function useLabourMode(): LabourModeStatus | null {
  return useLabourModeState()[0];
}
