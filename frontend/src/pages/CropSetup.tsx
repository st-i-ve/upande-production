import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, ArrowRight, Check, Lock, Plus } from "lucide-react";
import { RowsSkeleton } from "@/components/Loading";
import { PageShell } from "@/components/PageShell";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { CropStep, GroupStep } from "@/components/crop-setup/CropStep";
import { ForecastStep } from "@/components/crop-setup/ForecastStep";
import { DryMatterStep, HarvestStep, PropertiesStep } from "@/components/crop-setup/PropertySteps";
import { ReviewStep } from "@/components/crop-setup/ReviewStep";
import { CropVarietiesStep } from "@/components/crop-setup/VarietiesStep";
import { WhereStep } from "@/components/crop-setup/WhereStep";
import { STEP_INTROS, STEP_TITLES, buildPayload, emptyDraft, stepProblem, stepsFor, type Draft, type StepKey } from "@/components/crop-setup/model";
import type { StepProps } from "@/components/crop-setup/parts";
import { createCrop, getCropSetup, type CreatedCrop, type CropSetupData } from "@/lib/crop-setup-api";
import { isError } from "@/lib/frappe";
import { routeHash } from "@/lib/router";
import { cn } from "@/lib/utils";

/** Leaves the wizard for a page of the new crop's group: a full reload, so the sidebar and the crop group list
 *  (a new group included) come from a fresh bootstrap. */
function openFresh(hash: string) {
  window.location.hash = hash;
  window.location.reload();
}

const STEP_VIEWS: Record<Exclude<StepKey, "review">, (p: StepProps) => React.ReactNode> = {
  crop: CropStep,
  group: GroupStep,
  properties: PropertiesStep,
  harvest: HarvestStep,
  forecast: ForecastStep,
  drymatter: DryMatterStep,
  varieties: CropVarietiesStep,
  where: WhereStep,
};

/**
 * "Add a crop": a step-by-step wizard that takes a manager through everything a new crop needs (its category,
 * crop group, what it does, harvest, forecast, dry matter, varieties and blocks) and creates it all at once on the
 * review step. Reached from the desk's Production workspace, Settings and the sidebar (#/crop-setup). Never reads
 * the current crop: it is the same wherever it is opened from.
 */
export function CropSetup({ onOpen = openFresh }: { onOpen?: (hash: string) => void }) {
  const toast = useToast();
  const [data, setData] = useState<CropSetupData | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [step, setStep] = useState<StepKey>("crop");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<CreatedCrop | null>(null);

  const load = useCallback(async () => {
    const r = await getCropSetup();
    if (isError(r)) {
      setFailure(r.error);
      return;
    }
    setFailure(null);
    setData(r);
    setDraft((d) => ({ ...d, group_mode: r.sections.length ? d.group_mode : "new" }));
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const set = useCallback((patch: Partial<Draft>) => {
    setError(null);
    setDraft((d) => ({ ...d, ...patch }));
  }, []);

  const steps = useMemo(() => stepsFor(draft), [draft]);
  // a step that went away (dry matter unticked) falls back to the one before it
  const current: StepKey = steps.includes(step) ? step : steps[Math.max(0, steps.indexOf("varieties") - 1)];
  const index = steps.indexOf(current);
  const problem = data ? stepProblem(current, draft, data) : null;
  // a step pill opens when every step before it is complete
  const firstOpen = data ? steps.findIndex((s) => stepProblem(s, draft, data) !== null) : 0;
  const reachable = (i: number) => firstOpen === -1 || i <= firstOpen;
  const payload = useMemo(() => (data && current === "review" ? buildPayload(draft, data) : null), [data, draft, current]);

  async function create() {
    if (!data) return;
    setBusy(true);
    setError(null);
    const r = await createCrop(buildPayload(draft, data));
    setBusy(false);
    if (isError(r)) {
      setError(r.error);
      return;
    }
    toast(`${r.crop_name} is set up.`);
    setCreated(r);
  }

  function again() {
    setCreated(null);
    setDraft(emptyDraft());
    setStep("crop");
    void load();
  }

  const canEdit = !!data?.can_edit;
  const View = current === "review" ? null : STEP_VIEWS[current];

  return (
    <div className="flex min-w-0 flex-1 flex-col" data-testid="crop-setup">
      <PageShell
        title="Add a crop"
        eyebrow="Upande Production"
        description="Everything a new crop needs, one step at a time: what it is, the crop group it joins, what it does, how it is harvested and forecast, its varieties and where it grows. Nothing is saved until you create it on the last step."
      >
        {data && !canEdit && (
          <div role="note" className="flex items-center gap-2.5 rounded-[var(--sd-radius-toast)] bg-[var(--sd-alert-info)] px-4 py-3 text-[13px] font-medium text-[var(--sd-ink)]">
            <Lock className="h-4 w-4 shrink-0 text-[var(--sd-quiet)]" />
            Only a production manager can add a crop. You can walk through the steps, but not create it.
          </div>
        )}
        {failure ? (
          <p role="alert" className="text-[13px] text-[var(--sd-sev-high)]">{failure}</p>
        ) : !data ? (
          <RowsSkeleton rows={5} />
        ) : created ? (
          <section className="flex min-w-0 flex-col gap-3 rounded-[var(--sd-radius-lg)] bg-[var(--sd-card)] p-4 shadow-[var(--sd-shadow-1)] md:p-5" data-testid="cs-created">
            <h2 className="flex items-center gap-2 text-[17px] font-semibold text-[var(--sd-ink)]">
              <Check className="h-5 w-5 text-[var(--sd-data-green,#2f8f5b)]" /> {created.crop_name} is set up
            </h2>
            <ul className="flex flex-col gap-1 text-[13px] text-[var(--sd-muted)]">
              <li>In the crop group {created.crop_group}, category {created.category}.</li>
              {created.product && <li>Product item {created.product}.</li>}
              <li>{created.varieties.length ? `Varieties: ${created.varieties.join(", ")}.` : "No varieties yet."}</li>
              {created.cycles.length > 0 && <li>{created.cycles.length} first {created.cycles.length === 1 ? "cycle" : "cycles"} on {created.units.join(", ")}.</li>}
              {created.cycles.length === 0 && created.units.length > 0 && <li>Blocks moved into {created.crop_group}: {created.units.join(", ")}.</li>}
            </ul>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => onOpen(routeHash(created.crop_key, "overview"))}>Open {created.crop_group}</Button>
              <Button variant="outline" onClick={() => onOpen(routeHash(created.crop_key, "settings"))}>Crop settings</Button>
              <Button variant="outline" onClick={again}>
                <Plus className="h-4 w-4" /> Add another crop
              </Button>
            </div>
          </section>
        ) : (
          <div className="flex min-w-0 flex-col gap-5">
            <ol className="flex flex-row flex-wrap gap-1.5" aria-label="Crop setup steps">
              {steps.map((s, i) => (
                <li key={s}>
                  <button
                    type="button"
                    aria-current={s === current ? "step" : undefined}
                    disabled={!reachable(i)}
                    onClick={() => setStep(s)}
                    className={cn(
                      "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[12.5px] disabled:cursor-not-allowed disabled:opacity-50",
                      s === current
                        ? "border-[var(--sd-ink)] bg-[var(--sd-ink)] text-[var(--sd-card)]"
                        : i < index
                          ? "border-[var(--sd-line)] text-[var(--sd-ink)] hover:bg-[var(--sd-bg-soft)]"
                          : "border-[var(--sd-line)] text-[var(--sd-muted)] hover:bg-[var(--sd-bg-soft)]",
                    )}
                  >
                    <span className="tabular-nums">{i + 1}</span> {STEP_TITLES[s]}
                  </button>
                </li>
              ))}
            </ol>

            <section className="flex min-w-0 flex-col gap-4 rounded-[var(--sd-radius-lg)] bg-[var(--sd-card)] p-4 shadow-[var(--sd-shadow-1)] md:p-5" aria-label={STEP_TITLES[current]}>
              <div className="flex flex-col gap-1">
                <h2 className="text-[17px] font-semibold text-[var(--sd-ink)]">{STEP_TITLES[current]}</h2>
                <p className="max-w-[72ch] text-[13px] text-[var(--sd-muted)]">{STEP_INTROS[current]}</p>
              </div>
              {View ? (
                <View draft={draft} data={data} set={set} />
              ) : (
                payload && <ReviewStep draft={draft} data={data} payload={payload} steps={steps} onEdit={setStep} />
              )}
              {error && <p role="alert" className="text-[12.5px] text-[var(--sd-sev-high)]">{error}</p>}
            </section>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <Button variant="outline" onClick={() => setStep(steps[index - 1])} disabled={index === 0}>
                <ArrowLeft className="h-4 w-4" /> Back
              </Button>
              {current !== "review" ? (
                <div className="flex flex-wrap items-center gap-2">
                  {problem && <span className="text-[12px] text-[var(--sd-muted)]" data-testid="cs-step-problem">{problem}</span>}
                  <Button onClick={() => setStep(steps[index + 1])} disabled={!!problem}>
                    Next <ArrowRight className="h-4 w-4" />
                  </Button>
                </div>
              ) : (
                <Button onClick={() => void create()} disabled={busy || !canEdit}>
                  <Check className="h-4 w-4" /> {busy ? "Creating…" : `Create ${draft.crop_name.trim() || "the crop"}`}
                </Button>
              )}
            </div>
          </div>
        )}
      </PageShell>
    </div>
  );
}
