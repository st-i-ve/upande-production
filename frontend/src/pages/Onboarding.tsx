import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, ArrowRight, Check, Lock } from "lucide-react";
import { RowsSkeleton } from "@/components/Loading";
import { PageShell } from "@/components/PageShell";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { CropStep } from "@/components/onboarding/CropStep";
import { PluginsStep } from "@/components/onboarding/PluginsStep";
import { ReviewScreen } from "@/components/onboarding/ReviewScreen";
import { SectionCropsStep } from "@/components/onboarding/SectionCropsStep";
import { SectionsStep } from "@/components/onboarding/SectionsStep";
import { SamplingSetup } from "@/components/sampling/SamplingSetup";
import { STEP, STEPS, hasUnlockedSettings, placedCrops, type StepIndex } from "@/components/onboarding/shared";
import { VarietiesStep } from "@/components/onboarding/VarietiesStep";
import type { Boot } from "@/lib/api";
import { getPropertyCatalog, type PropertyDef } from "@/lib/crop-properties-api";
import { isError } from "@/lib/frappe";
import { completeOnboarding, getOnboarding, type OnboardingData } from "@/lib/onboarding-api";
import { cn } from "@/lib/utils";

const LAST = (STEPS.length - 1) as StepIndex;

/**
 * The farm setup: a step-by-step wizard on a blank site, a review screen on a site that already has data (whose
 * Edit buttons open the matching step). Rendered by App before any section exists, so it never reads the current
 * crop; it takes the bootstrap and calls `onDone` once the setup is marked complete.
 */
export function Onboarding({ boot, onDone }: { boot: Boot; onDone: () => void }) {
  const toast = useToast();
  const [data, setData] = useState<OnboardingData | null>(null);
  const [catalog, setCatalog] = useState<PropertyDef[] | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  // "review" shows the review screen; a number is a wizard step
  const [view, setView] = useState<"review" | StepIndex | null>(null);
  const [fromReview, setFromReview] = useState(false);
  const [crop, setCrop] = useState<string | null>(null);
  const [finishing, setFinishing] = useState(false);

  const load = useCallback(async () => {
    const r = await getOnboarding();
    if (isError(r)) {
      setFailure(r.error);
      return;
    }
    setFailure(null);
    setData(r);
    setView((v) => v ?? (r.mode === "review" ? "review" : 0));
  }, []);

  useEffect(() => {
    void load();
    void Promise.resolve(getPropertyCatalog()).then((r) => r && !isError(r) && setCatalog(r.properties));
  }, [load]);

  const placed = useMemo(() => (data ? placedCrops(data) : []), [data]);
  const withSettings = useMemo(() => placed.filter((c) => hasUnlockedSettings(c, catalog)), [placed, catalog]);
  const canEdit = data ? data.can_edit : !!boot.can_manage;

  async function finish() {
    setFinishing(true);
    const r = await completeOnboarding();
    setFinishing(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    toast("Setup saved.");
    onDone();
  }

  const reviewing = view === "review";
  const step = typeof view === "number" ? view : 0;
  const title = reviewing ? "Review the farm setup" : "Set up the farm";

  return (
    <div className="flex min-w-0 flex-1 flex-col" data-testid="onboarding">
      <PageShell
        title={title}
        eyebrow="Upande Production"
        description={
          reviewing
            ? "What the setup read from this site's crop groups, crops and varieties."
            : "Crop groups, the crops each holds, what each crop does, the settings that follow and how each crop is sampled. You can come back to this from Settings."
        }
      >
        {!canEdit && (
          <div role="note" className="flex items-center gap-2.5 rounded-[var(--sd-radius-toast)] bg-[var(--sd-alert-info)] px-4 py-3 text-[13px] font-medium text-[var(--sd-ink)]">
            <Lock className="h-4 w-4 shrink-0 text-[var(--sd-quiet)]" />
            Only a production manager can change the farm setup.
          </div>
        )}
        {failure ? (
          <p role="alert" className="text-[13px] text-[var(--sd-sev-high)]">{failure}</p>
        ) : !data || view === null ? (
          <RowsSkeleton rows={5} />
        ) : reviewing ? (
          <>
            <ReviewScreen
              data={data}
              catalog={catalog}
              onEdit={(s, c) => {
                if (c) setCrop(c);
                setFromReview(true);
                setView(s);
              }}
            />
            {canEdit && (
              <div className="flex flex-wrap justify-end gap-2">
                <Button onClick={() => void finish()} disabled={finishing}>
                  <Check className="h-4 w-4" /> {finishing ? "Saving…" : "Looks right"}
                </Button>
              </div>
            )}
          </>
        ) : (
          <div className="flex min-w-0 flex-col gap-5">
            <ol className="flex flex-row flex-wrap gap-1.5" aria-label="Setup steps">
              {STEPS.map((label, i) => (
                <li key={label}>
                  <button
                    type="button"
                    aria-current={i === step ? "step" : undefined}
                    onClick={() => setView(i as StepIndex)}
                    className={cn(
                      "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[12.5px]",
                      i === step
                        ? "border-[var(--sd-ink)] bg-[var(--sd-ink)] text-[var(--sd-card)]"
                        : i < step
                          ? "border-[var(--sd-line)] text-[var(--sd-ink)] hover:bg-[var(--sd-bg-soft)]"
                          : "border-[var(--sd-line)] text-[var(--sd-muted)] hover:bg-[var(--sd-bg-soft)]",
                    )}
                  >
                    <span className="tabular-nums">{i + 1}</span> {label}
                  </button>
                </li>
              ))}
            </ol>

            <section className="flex min-w-0 flex-col gap-4 rounded-[var(--sd-radius-lg)] bg-[var(--sd-card)] p-4 shadow-[var(--sd-shadow-1)] md:p-5" aria-label={STEPS[step]}>
              <h2 className="text-[17px] font-semibold text-[var(--sd-ink)]">{STEPS[step]}</h2>
              {step === STEP.sections && <SectionsStep data={data} onChanged={() => void load()} />}
              {step === STEP.crops && <SectionCropsStep data={data} onChanged={() => void load()} />}
              {step === STEP.properties && (
                <CropStep
                  crops={placed}
                  mode="properties"
                  catalog={catalog}
                  selected={crop}
                  onSelect={setCrop}
                  onSaved={() => void load()}
                  intro="Tick what each crop does. Each tick unlocks only its own settings (next step) and the pages that need it. A sub-crop can differ from its crop."
                  empty="Place crops in crop groups first."
                />
              )}
              {step === STEP.settings && (
                <CropStep
                  crops={withSettings}
                  mode="settings"
                  catalog={catalog}
                  selected={crop}
                  onSelect={setCrop}
                  onSaved={() => void load()}
                  intro="Only the settings the ticked properties unlock, crop by crop."
                  empty="No crop has a ticked property with settings to fill in."
                />
              )}
              {step === STEP.sampling && <SamplingSetup crops={placed} selected={crop} onSelect={setCrop} />}
              {step === STEP.varieties && <VarietiesStep data={data} />}
              {step === STEP.plugins && <PluginsStep data={data} canEdit={canEdit} onSaved={() => void load()} />}
            </section>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" onClick={() => setView((step - 1) as StepIndex)} disabled={step === 0}>
                  <ArrowLeft className="h-4 w-4" /> Back
                </Button>
                {fromReview && (
                  <Button variant="outline" onClick={() => setView("review")}>
                    Back to review
                  </Button>
                )}
              </div>
              {step < LAST ? (
                <div className="flex flex-wrap items-center gap-2">
                  {step === STEP.sections && data.sections.length === 0 && (
                    <span className="text-[12px] text-[var(--sd-muted)]">Add a crop group to go on.</span>
                  )}
                  <Button onClick={() => setView((step + 1) as StepIndex)} disabled={step === STEP.sections && data.sections.length === 0}>
                    Next <ArrowRight className="h-4 w-4" />
                  </Button>
                </div>
              ) : (
                canEdit && (
                  <Button onClick={() => void finish()} disabled={finishing}>
                    <Check className="h-4 w-4" /> {finishing ? "Saving…" : "Finish"}
                  </Button>
                )
              )}
            </div>
          </div>
        )}
      </PageShell>
    </div>
  );
}
