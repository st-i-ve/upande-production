import { ExternalLink } from "lucide-react";
import type { OnboardingData } from "@/lib/onboarding-api";

/** Desk form where the labour term, approvals and pay settings live. */
export const SETTINGS_DESK_URL = "/app/upande-production-settings";

/** Step 6: the labour term (set on the desk) and the plug-in apps installed on this site. */
export function PluginsStep({ data }: { data: OnboardingData }) {
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <section className="flex flex-col gap-1.5">
        <h4 className="text-[13.5px] font-semibold text-[var(--sd-ink)]">Labour</h4>
        <p className="text-[13px] text-[var(--sd-muted)]">
          Casual workers are called <strong className="font-medium text-[var(--sd-ink)]">{data.labour_term.plural}</strong> (one {data.labour_term.singular.toLowerCase()}) on this farm.
          The term, approvals and pay rules are set in{" "}
          <a href={SETTINGS_DESK_URL} className="inline-flex items-center gap-1 text-[var(--sd-ink)] underline underline-offset-2">
            Upande Production Settings <ExternalLink className="h-3 w-3" />
          </a>
          .
        </p>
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
