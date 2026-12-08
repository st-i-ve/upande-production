import { useCallback, useEffect, useState } from "react";
import { RowsSkeleton } from "@/components/Loading";
import { isError } from "@/lib/frappe";
import { getSamplingCatalog, type SamplingCatalog } from "@/lib/sampling-api";
import { cn } from "@/lib/utils";
import { CropSamplingEditor } from "./CropSamplingEditor";
import { SamplingTypesEditor } from "./SamplingTypesEditor";

/**
 * The sampling setup: the farm's sampling types and methods, then crop by crop which types it samples and the default
 * method of each. The setup wizard's Sampling step and Settings > Sampling render this.
 */
export function SamplingSetup({
  crops,
  selected,
  onSelect,
  empty = "Place crops in crop groups first.",
}: {
  crops: { name: string; crop_name: string }[];
  selected: string | null;
  onSelect: (name: string) => void;
  empty?: string;
}) {
  const [catalog, setCatalog] = useState<SamplingCatalog | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  // bumped after the catalog changes, so the crop editor re-reads what its rows resolve to
  const [version, setVersion] = useState(0);

  const load = useCallback(async () => {
    const r = await getSamplingCatalog();
    if (isError(r)) {
      setFailure(r.error);
      return;
    }
    setFailure(null);
    setCatalog(r);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const current = crops.find((c) => c.name === selected) ?? crops[0] ?? null;
  useEffect(() => {
    if (current && current.name !== selected) onSelect(current.name);
  }, [current, selected, onSelect]);

  if (failure) return <p role="alert" className="text-[13px] text-[var(--sd-sev-high)]">{failure}</p>;
  if (!catalog) return <RowsSkeleton rows={4} />;

  return (
    <div className="flex min-w-0 flex-col gap-5" data-testid="sampling-setup">
      <div className="flex min-w-0 flex-col gap-2">
        <h3 className="text-[14px] font-semibold text-[var(--sd-ink)]">Sampling types and methods</h3>
        <p className="max-w-[68ch] text-[13px] text-[var(--sd-muted)]">
          What the farm samples (a bed, a plant, a fruit or the whole unit) and, for each, how a value is obtained: weighed wet and dry so the % is computed (oven drying), read straight off a machine (direct reading), counted or measured. Add your own; the starting ones can be changed or deleted.
        </p>
        <SamplingTypesEditor
          catalog={catalog}
          onChanged={() => {
            void load();
            setVersion((v) => v + 1);
          }}
        />
      </div>
      <div className="flex min-w-0 flex-col gap-2">
        <h3 className="text-[14px] font-semibold text-[var(--sd-ink)]">Sampling per crop</h3>
        {!crops.length ? (
          <p className="text-[13px] text-[var(--sd-muted)]">{empty}</p>
        ) : (
          <>
            <p className="max-w-[68ch] text-[13px] text-[var(--sd-muted)]">Switch on the types each crop is sampled for and pick the method it uses by default; a test can still name another method.</p>
            <div role="tablist" aria-label="Crop" className="flex flex-wrap gap-1.5">
              {crops.map((c) => (
                <button
                  key={c.name}
                  type="button"
                  role="tab"
                  aria-selected={current?.name === c.name}
                  onClick={() => onSelect(c.name)}
                  className={cn(
                    "rounded-full border px-3 py-1 text-[12.5px]",
                    current?.name === c.name ? "border-[var(--sd-ink)] bg-[var(--sd-ink)] text-[var(--sd-card)]" : "border-[var(--sd-line)] text-[var(--sd-muted)] hover:bg-[var(--sd-bg-soft)]",
                  )}
                >
                  {c.crop_name}
                </button>
              ))}
            </div>
            {current && <CropSamplingEditor key={`${current.name}:${version}`} fieldCrop={current.name} catalog={catalog} />}
          </>
        )}
      </div>
    </div>
  );
}
