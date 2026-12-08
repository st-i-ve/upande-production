import { Pencil } from "lucide-react";
import { LAYOUT_LABELS } from "@/components/onboarding/shared";
import { Button } from "@/components/ui/button";
import type { CreateCropPayload, CropSetupData } from "@/lib/crop-setup-api";
import { METHOD_FIELDS, STEP_TITLES, fieldLabel, type Draft, type StepKey } from "./model";

function Part({ step, title, onEdit, children }: { step: StepKey; title: string; onEdit: (s: StepKey) => void; children: React.ReactNode }) {
  return (
    <section className="flex min-w-0 flex-col gap-2 py-3" data-testid={`cs-review-${step}`}>
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-[13.5px] font-semibold text-[var(--sd-ink)]">{title}</h3>
        <Button variant="outline" size="sm" aria-label={`Edit ${title}`} onClick={() => onEdit(step)}>
          <Pencil className="h-3.5 w-3.5" /> Edit
        </Button>
      </div>
      <div className="flex flex-col gap-1 text-[12.5px] text-[var(--sd-muted)]">{children}</div>
    </section>
  );
}

const Row = ({ k, v }: { k: string; v: React.ReactNode }) => (
  <p>
    <span className="text-[var(--sd-quiet)]">{k}: </span>
    <span className="text-[var(--sd-ink)]">{v}</span>
  </p>
);

/** Step 9: everything the payload holds, read back in words, each part with an Edit that opens its step. */
export function ReviewStep({
  draft,
  data,
  payload,
  steps,
  onEdit,
}: {
  draft: Draft;
  data: CropSetupData;
  payload: CreateCropPayload;
  steps: StepKey[];
  onEdit: (s: StepKey) => void;
}) {
  const { crop, group, forecast } = payload;
  const labels = new Map(data.properties.map((p) => [p.key, p.label]));
  const fieldLabels = new Map(data.properties.flatMap((p) => [...p.settings.map((s) => [s.fieldname, s.label] as const), ...p.tables.map((t) => [t.fieldname, t.label] as const)]));
  const ticked = Object.entries(payload.properties).filter(([, v]) => v).map(([k]) => labels.get(k) ?? k);
  const settings = [
    ...Object.entries(payload.values).filter(([, v]) => v !== null && v !== "").map(([k, v]) => `${fieldLabels.get(k) ?? k}: ${v}`),
    ...Object.entries(payload.tables).map(([k, rows]) => `${fieldLabels.get(k) ?? k}: ${rows.length} ${rows.length === 1 ? "row" : "rows"}`),
  ];
  const section = "section" in group ? data.sections.find((s) => s.name === group.section) : null;
  const uom = crop.harvest_uom;
  return (
    <div className="flex min-w-0 flex-col divide-y divide-[var(--sd-line-soft)]" data-testid="cs-review">
      <Part step="crop" title={STEP_TITLES.crop} onEdit={onEdit}>
        <Row k="Name" v={crop.crop_name} />
        <Row k="Category" v={crop.new_crop_group ? `${crop.new_crop_group.group_name} (new${crop.new_crop_group.parent ? `, inside ${crop.new_crop_group.parent}` : ""})` : crop.crop_group} />
        <Row k="Harvested in" v={uom} />
        <Row k="Product item" v={crop.product ? crop.product : "None"} />
      </Part>
      <Part step="group" title={STEP_TITLES.group} onEdit={onEdit}>
        {"section" in group ? (
          <Row k="Joins" v={`${section?.crop_name || group.section}${section?.crops.length ? ` (with ${section.crops.join(", ")})` : ""}`} />
        ) : (
          <>
            <Row k="New crop group" v={`${group.new.crop_name}, with its own dashboard`} />
            <Row k="Laid out as" v={LAYOUT_LABELS[group.new.layout]} />
            <Row k="Units" v={[group.new.parent_unit_label, group.new.unit_label, group.new.sub_unit_label].filter(Boolean).join(" › ")} />
          </>
        )}
      </Part>
      <Part step="properties" title={STEP_TITLES.properties} onEdit={onEdit}>
        <Row k="Ticked" v={ticked.length ? ticked.join(", ") : "Nothing: the crop gets the standard pages only"} />
        {settings.length > 0 && <Row k="Settings" v={settings.join("; ")} />}
      </Part>
      <Part step="harvest" title={STEP_TITLES.harvest} onEdit={onEdit}>
        <Row
          k="Counted"
          v={payload.properties.harvested_in_containers
            ? payload.values.harvest_container
              ? `In ${String(payload.values.harvest_container).toLowerCase()}${payload.values.content_per_container ? ` of ${payload.values.content_per_container} ${uom}` : ""}`
              : "In containers, none chosen yet (weighed until one is)"
            : `Weighed or counted in ${uom}`}
        />
      </Part>
      <Part step="forecast" title={STEP_TITLES.forecast} onEdit={onEdit}>
        <Row k="Method" v={forecast.method} />
        {METHOD_FIELDS[forecast.method].map((f) => (forecast[f] !== undefined ? <Row key={f} k={fieldLabel(f, uom)} v={forecast[f]} /> : null))}
        {forecast.yield_by_age && <Row k="Yield by tree age" v={forecast.yield_by_age.map((r) => `${r.age_years} y: ${r.kg_per_plant} ${uom}`).join(", ") || "—"} />}
        {forecast.method !== "Manual" && (
          <Row
            k="Harvest"
            v={`${forecast.harvest_pattern ?? "Once"}${forecast.weeks_to_first_harvest !== undefined ? `, ${forecast.weeks_to_first_harvest} weeks after planting` : ""}${forecast.harvest_window_weeks !== undefined ? `, over ${forecast.harvest_window_weeks} weeks` : ""}${forecast.harvest_interval_weeks !== undefined ? `, every ${forecast.harvest_interval_weeks} weeks` : ""}`}
          />
        )}
        {forecast.losses_pct !== undefined && <Row k="Losses" v={`${forecast.losses_pct} %`} />}
        {forecast.samples_correct ? <Row k="Yield samples" v="correct the forecast" /> : null}
      </Part>
      {steps.includes("drymatter") && (
        <Part step="drymatter" title={STEP_TITLES.drymatter} onEdit={onEdit}>
          <Row k="Dry matter" v="tested; its settings are listed under What it does" />
        </Part>
      )}
      <Part step="varieties" title={STEP_TITLES.varieties} onEdit={onEdit}>
        {payload.varieties.length === 0 ? (
          <p>None</p>
        ) : (
          payload.varieties.map((v) => (
            <Row
              key={v.variety_name}
              k={v.variety_name}
              v={[`item ${v.item || v.variety_name}`, ...METHOD_FIELDS[forecast.method].filter((f) => v[f] !== undefined).map((f) => `${fieldLabel(f, uom)} ${v[f]}`)].join(", ")}
            />
          ))
        )}
      </Part>
      <Part step="where" title={STEP_TITLES.where} onEdit={onEdit}>
        {payload.units.length === 0 ? (
          <p>Later</p>
        ) : (
          <>
            <Row k="Blocks" v={payload.units.join(", ")} />
            <Row
              k="First cycle"
              v={payload.first_cycle
                ? `${payload.first_cycle.status} from ${payload.first_cycle.start_date}${payload.first_cycle.variety ? `, ${payload.first_cycle.variety}` : ""}`
                : draft.where === "now" ? "None: the blocks move into the crop group" : "—"}
            />
          </>
        )}
      </Part>
    </div>
  );
}
