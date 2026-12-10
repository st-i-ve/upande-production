import type { ReactNode } from "react";
import { STATUS_LABEL, statusColour, type KeyEventStatus } from "@/lib/key-events-api";
import { cn } from "@/lib/utils";

const ORDER: KeyEventStatus[] = ["actual", "assumed", "proposed"];

/** What the key-event colours mean (Plan week picker, Cycles timeline); `children` adds page-specific entries. */
export function KeyEventLegend({ className, children }: { className?: string; children?: ReactNode }) {
  return (
    <div data-testid="key-event-legend" className={cn("flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[var(--sd-muted)]", className)}>
      {ORDER.map((s) => (
        <span key={s} data-testid={`key-legend-${s}`} className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full" style={{ background: statusColour(s) }} />
          {STATUS_LABEL[s]}
        </span>
      ))}
      {children}
    </div>
  );
}
