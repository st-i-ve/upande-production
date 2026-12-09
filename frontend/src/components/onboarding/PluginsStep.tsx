import { ExternalLink } from "lucide-react";
import { LabourTermForm } from "@/components/settings/LabourTermForm";
import type { OnboardingData } from "@/lib/onboarding-api";

/** Desk form where the approval settings live. */
export const SETTINGS_DESK_URL = "/app/upande-production-settings";

/** Step 7: what the farm calls its casual workers (asked here, editable later in Settings > Labour) and the plug-in
 *  apps installed on this site. */
export function PluginsStep({ data, canEdit = false, onSaved }: { data: OnboardingData; canEdit?: boolean; onSaved?: () => void }) {
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <section className="flex flex-col gap-1.5">
        <h4 className="text-[13.5px] font-semibold text-[var(--sd-ink)]">Labour</h4>
        <p className="text-[13px] text-[var(--sd-muted)]">
          Casual workers are called <strong className="font-medium text-[var(--sd-ink)]">{data.labour_term.plural}</strong> (one {data.labour_term.singular.toLowerCase()}) on this farm.
          You can change the word later in Settings &gt; Labour. Approval rules are set in{" "}
          <a href={SETTINGS_DESK_URL} className="inline-flex items-center gap-1 text-[var(--sd-ink)] underline underline-offset-2">
            Upande Production Settings <ExternalLink className="h-3 w-3" />
          </a>
          .
        </p>
        <LabourTermForm term={data.labour_term} canEdit={canEdit} onSaved={onSaved} />
      </section>
      <section className="flex flex-col gap-1.5">
        <h4 className="text-[13.5px] font-semibold text-[var(--sd-ink)]">Plug-ins</h4>
        {data.plugins.length === 0 ? (
          <p className="text-[13px] text-[var(--sd-muted)]">No plug-in apps are installed on this site.</p>
        ) : (
          <ul className="flex flex-col gap-1" data-testid="plugins">
            {data.plugins.map((p) => (
              <li key={`${p.group}|${p.label}|${p.url}`} className="text-[13px] text-[var(--sd-ink)]">
                <span className="font-medium">{p.group}</span> <span className="text-[var(--sd-muted)]">· {p.label}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
