import { coerce } from "@/components/onboarding/CropPropertiesEditor";
import type { CropProperty, TableRow } from "@/lib/crop-properties-api";
import type { CreateCropPayload, CropSetupData, ForecastInput, HarvestPattern, VarietyInput } from "@/lib/crop-setup-api";
import type { ForecastMethod } from "@/lib/forecast-api";
import type { Layout } from "@/lib/onboarding-api";
import type { PropertyKey } from "@/lib/properties";

/**
 * The "Add a crop" wizard's state and the pure rules around it: which steps show (they follow the ticked
 * properties), what blocks Next on each step, and the one payload create_crop receives. Nothing here knows a crop by
 * name: every choice follows from the property ticks and the forecast method.
 */

export type StepKey = "crop" | "group" | "properties" | "harvest" | "forecast" | "drymatter" | "varieties" | "where" | "review";

export const STEP_TITLES: Record<StepKey, string> = {
  crop: "The crop",
  group: "Crop group",
  properties: "What it does",
  harvest: "Harvest",
  forecast: "Forecast",
  drymatter: "Dry matter",
  varieties: "Varieties",
  where: "Where it grows",
  review: "Review",
};

export const STEP_INTROS: Record<StepKey, string> = {
  crop: "Name the crop and say what it is: its category, the unit it is harvested in and the item its harvest is stocked as.",
  group: "A crop sits in exactly one crop group. Dashboards, plans and units are kept per crop group, so crops that share land and teams belong together. A new crop group gets its own dashboard.",
  properties: "Tick what this crop does. Each tick switches on its own pages and settings; leave a tick off and nobody sees screens the crop does not need. You can change these later in Settings.",
  harvest: "How a harvest of this crop is counted. Only the parts its ticks need are asked.",
  forecast: "How the crop's harvest is forecast. Pick a method, then give the figures it works from. Varieties take these figures unless they give their own.",
  drymatter: "Dry matter testing is ticked: say how the crop's maturity is followed and what counts as ready.",
  varieties: "The varieties of this crop you grow. Each needs an item for its harvest; a new item is made for you. A variety's own yield wins over the crop's.",
  where: "Put the crop on units now, or leave it for later. With crop cycles you can start the first cycle on each unit straight away.",
  review: "Check everything below, then create the crop. Nothing is saved until you do: if anything fails, nothing is made.",
};

/** What each tick switches on, in plain words. */
export const PROPERTY_EXPLAIN: Record<PropertyKey, string> = {
  uses_crop_cycles: "Plantings run in cycles from planting to clearing: adds the Crop Cycles page and per-cycle costs and forecasts.",
  has_flowering: "Track flowering or bud stages and the weeks to first flowering.",
  has_stem_lengths: "Grade the harvest by stem length (a list of lengths to pick from).",
  has_cut_stages: "Harvest at set cut stages: adds the Cut Stages page on bed crop groups.",
  has_head_size: "Record a head size on harvests, with a default and whether it must be given.",
  harvested_in_containers: "Harvests are counted in crates, buckets, bunches or bags instead of weighed.",
  has_count_sizes: "Sort the harvest into count sizes (fruits per box).",
  has_flushes: "Cut again and again from one planting: weeks between cuts and flushes per planting, and the Per cut forecast.",
  dry_matter_testing: "Test maturity by dry matter: adds the Dry Matter pages and a step to set the target.",
  grown_for_food: "Grown to be eaten (fruit, vegetables, herbs). Untick for flowers, fodder and silage.",
  grown_for_silage: "Grown for silage: adds the Silage page for silage cycles, pit stock and cost per kg.",
  has_irrigation: "Irrigated: adds the Irrigation page for runs and water use, with a weekly target.",
  harvest_grading: "Graded at harvest: adds the Harvest Grading page with the crop's grades.",
  tree_yield_model: "A tree crop forecast by tree age: adds Season Outlook, Unit Forecast, Harvest Calendar and Picking Plan.",
};

/** Properties whose settings the Harvest, Forecast and Dry matter steps ask; the others' sit under their tick. */
export const HARVEST_PROPS: PropertyKey[] = ["harvested_in_containers", "harvest_grading", "has_count_sizes"];
export const FORECAST_PROPS: PropertyKey[] = ["has_flushes"];
export const DRY_MATTER_PROPS: PropertyKey[] = ["dry_matter_testing"];
export const OWN_STEP_PROPS = new Set<string>([...HARVEST_PROPS, ...FORECAST_PROPS, ...DRY_MATTER_PROPS]);

export const METHODS: ForecastMethod[] = ["Tree model", "Per hectare", "Per plant", "Per cut", "Manual"];

export const METHOD_EXPLAIN: Record<ForecastMethod, string> = {
  "Tree model": "The trees' yield at their age (a yield-by-age table), swung for on and off years. Needs the tree yield model tick.",
  "Per hectare": "Each cycle's area times an expected yield per hectare.",
  "Per plant": "Each cycle's plants times an expected yield per plant.",
  "Per cut": "Plants times the yield of each cut, at every cut of the planting.",
  Manual: "Typed in by hand each season; nothing is worked out.",
};

export type NumberField = "expected_yield_per_ha" | "expected_yield_per_plant" | "plants_per_ha" | "stems_per_cut" | "total_flushes";

/** The variety figures each method reads (mirror of logic/crop_setup.METHOD_FIELDS). */
export const METHOD_FIELDS: Record<ForecastMethod, NumberField[]> = {
  "Tree model": [],
  "Per hectare": ["expected_yield_per_ha"],
  "Per plant": ["expected_yield_per_plant", "plants_per_ha"],
  "Per cut": ["stems_per_cut", "total_flushes", "plants_per_ha"],
  Manual: [],
};

/** The figure a method cannot run without (plants per ha is optional: a cycle's plant count is used). */
export const REQUIRED_FIELDS: Record<ForecastMethod, NumberField[]> = {
  "Tree model": [],
  "Per hectare": ["expected_yield_per_ha"],
  "Per plant": ["expected_yield_per_plant"],
  "Per cut": ["stems_per_cut", "total_flushes"],
  Manual: [],
};

export function fieldLabel(f: NumberField, uom: string): string {
  const u = uom || "units";
  switch (f) {
    case "expected_yield_per_ha":
      return `Yield per hectare (${u})`;
    case "expected_yield_per_plant":
      return `Yield per plant (${u})`;
    case "plants_per_ha":
      return "Plants per hectare";
    case "stems_per_cut":
      return `Yield per plant per cut (${u})`;
    case "total_flushes":
      return "Cuts (flushes) per planting";
  }
}

export interface VarietyDraft {
  variety_name: string;
  item: string;
  /** The variety's own figures; blank takes the crop's. */
  figures: Partial<Record<NumberField, string>>;
}

export interface Draft {
  crop_name: string;
  category_mode: "existing" | "new";
  category: string;
  new_category: string;
  new_category_parent: string;
  harvest_uom: string;
  product: string;
  color: string;
  group_mode: "existing" | "new";
  section: string;
  new_group: { crop_name: string; layout: Layout; parent_unit_label: string; unit_label: string; sub_unit_label: string };
  ticks: Record<string, 0 | 1>;
  values: Record<string, unknown>;
  tables: Record<string, TableRow[]>;
  forecast: {
    method: ForecastMethod | "";
    figures: Partial<Record<NumberField, string>>;
    losses_pct: string;
    samples_correct: boolean;
    weeks_to_first_harvest: string;
    harvest_pattern: HarvestPattern;
    harvest_window_weeks: string;
    harvest_interval_weeks: string;
    yield_by_age: TableRow[];
  };
  varieties: VarietyDraft[];
  where: "later" | "now";
  units: string[];
  first_cycle: boolean;
  cycle_start: string;
  cycle_status: "Planned" | "Active";
  cycle_variety: string;
}

export function emptyDraft(today = new Date().toISOString().slice(0, 10)): Draft {
  return {
    crop_name: "",
    category_mode: "existing",
    category: "",
    new_category: "",
    new_category_parent: "",
    harvest_uom: "Kg",
    product: "",
    color: "#3f7d3a",
    group_mode: "existing",
    section: "",
    new_group: { crop_name: "", layout: "fields", parent_unit_label: "", unit_label: "", sub_unit_label: "" },
    ticks: {},
    values: {},
    tables: {},
    forecast: {
      method: "",
      figures: {},
      losses_pct: "",
      samples_correct: false,
      weeks_to_first_harvest: "",
      harvest_pattern: "Once",
      harvest_window_weeks: "",
      harvest_interval_weeks: "",
      yield_by_age: [],
    },
    varieties: [{ variety_name: "", item: "", figures: {} }],
    where: "later",
    units: [],
    first_cycle: false,
    cycle_start: today,
    cycle_status: "Planned",
    cycle_variety: "",
  };
}

const on = (d: Draft, k: string) => !!d.ticks[k];

/** The steps, in order: Dry matter only when it is ticked. */
export function stepsFor(d: Draft): StepKey[] {
  const out: StepKey[] = ["crop", "group", "properties", "harvest", "forecast"];
  if (on(d, "dry_matter_testing")) out.push("drymatter");
  out.push("varieties", "where", "review");
  return out;
}

/** The method the ticks point to before the user picks one (like forecast.default_method). */
export function suggestedMethod(d: Draft): ForecastMethod {
  if (on(d, "tree_yield_model")) return "Tree model";
  if (on(d, "has_flushes")) return "Per cut";
  return "Per hectare";
}

const filled = (v: unknown) => v !== undefined && v !== null && String(v).trim() !== "";
const num = (v: unknown) => Number(String(v ?? "").trim());

/** A variety's figure: its own when given, else the crop's. */
export function figureOf(d: Draft, v: VarietyDraft, f: NumberField): string {
  return filled(v.figures[f]) ? String(v.figures[f]) : String(d.forecast.figures[f] ?? "");
}

/** Why a method cannot run on this draft, or null (mirror of forecast.missing_inputs). */
export function methodMissing(method: ForecastMethod | "", d: Draft): string | null {
  if (!method || method === "Manual") return null;
  if (method === "Tree model") {
    if (!on(d, "tree_yield_model")) return "Tick Tree yield model on What it does first.";
    if (!d.forecast.yield_by_age.some((r) => num(r.kg_per_plant) > 0)) return "Give the yield by tree age.";
    return null;
  }
  const named = d.varieties.filter((v) => v.variety_name.trim());
  const needs = REQUIRED_FIELDS[method];
  const ok = (v: VarietyDraft | null) =>
    needs.every((f) => {
      if (f === "total_flushes" && !(num(v ? figureOf(d, v, f) : d.forecast.figures[f]) > 0)) return num(d.values.flushes_per_planting) > 0;
      return num(v ? figureOf(d, v, f) : d.forecast.figures[f]) > 0;
    });
  if (named.length ? !named.some((v) => ok(v)) : !ok(null)) {
    return `Give the ${needs.map((f) => fieldLabel(f, "").replace(/ \(.*\)$/, "").toLowerCase()).join(" and ")}.`;
  }
  return null;
}

/** The property settings (scalar fields and tables) of the given ticked properties. */
export function settingsOf(properties: CropProperty[], keys: Iterable<string>): CropProperty[] {
  const want = new Set(keys);
  return properties.filter((p) => want.has(p.key) && (p.settings.length > 0 || p.tables.length > 0));
}

const trimmed = (s: string) => s.trim();

/** What stops Next on a step, or null. The server checks everything again on create. */
export function stepProblem(step: StepKey, d: Draft, data: CropSetupData): string | null {
  switch (step) {
    case "crop": {
      const name = trimmed(d.crop_name);
      if (!name) return "Give the crop a name.";
      if (data.crops.some((c) => c.toLowerCase() === name.toLowerCase())) return `A crop called ${name} already exists.`;
      if (d.category_mode === "existing" && !d.category) return "Choose the crop category, or make a new one.";
      if (d.category_mode === "new") {
        const n = trimmed(d.new_category);
        if (!n) return "Name the new crop category.";
        if (data.crop_categories.some((c) => c.name.toLowerCase() === n.toLowerCase())) return `The crop category ${n} already exists: pick it instead.`;
      }
      if (!trimmed(d.harvest_uom)) return "Choose the unit this crop is harvested in.";
      return null;
    }
    case "group": {
      if (d.group_mode === "existing") return d.section ? null : "Choose the crop group, or make a new one.";
      const g = d.new_group;
      const n = trimmed(g.crop_name);
      if (!n) return "Name the new crop group.";
      if (data.sections.some((s) => s.name.toLowerCase() === n.toLowerCase() || (s.crop_name || "").toLowerCase() === n.toLowerCase()))
        return `A crop group called ${n} already exists: join it instead.`;
      if (!trimmed(g.unit_label)) return "Say what one unit of the new crop group is called.";
      return null;
    }
    case "forecast": {
      if (!d.forecast.method) return "Choose how this crop is forecast.";
      if (num(d.forecast.losses_pct) < 0 || num(d.forecast.losses_pct) > 100) return "Losses must be between 0 and 100 %.";
      if (d.forecast.method !== "Manual" && d.forecast.harvest_pattern === "Interval" && !(num(d.forecast.harvest_interval_weeks) > 0))
        return "Say how many weeks apart the picks are.";
      if (d.forecast.method === "Tree model") return methodMissing("Tree model", d);
      return null;
    }
    case "drymatter": {
      const target = num(d.values.dry_matter_target_pct);
      const top = num(d.values.dry_matter_max_pct);
      if (target && top && target > top) return "The dry matter target cannot be above the maximum.";
      return null;
    }
    case "varieties": {
      const named = d.varieties.filter((v) => v.variety_name.trim() || v.item.trim() || Object.values(v.figures).some(filled));
      if (named.some((v) => !v.variety_name.trim())) return "Give every variety a name.";
      const names = named.map((v) => v.variety_name.trim().toLowerCase());
      if (new Set(names).size !== names.length) return "A variety is listed twice.";
      if (d.forecast.method && d.forecast.method !== "Manual" && named.length === 0)
        return `Add a variety: the ${d.forecast.method} forecast reads its figures from the varieties.`;
      return methodMissing(d.forecast.method, d);
    }
    case "where": {
      if (d.where === "later") return null;
      if (!d.units.length) return "Pick the units, or choose Later.";
      if (d.first_cycle && !d.cycle_start) return "Give the first cycle a start date.";
      return null;
    }
    default:
      return null;
  }
}

/** True when the crop group the crop goes in runs crop cycles (a new group takes the crop's tick). */
export function groupUsesCycles(d: Draft, data: CropSetupData): boolean {
  if (d.group_mode === "new") return on(d, "uses_crop_cycles");
  const s = data.sections.find((x) => x.name === d.section);
  return s?.uses_crop_cycles === undefined ? true : !!Number(s.uses_crop_cycles);
}

/** A first cycle can be started: the crop runs cycles and so does its group. */
export function canStartCycle(d: Draft, data: CropSetupData): boolean {
  return on(d, "uses_crop_cycles") && groupUsesCycles(d, data);
}

const numberOrUndefined = (v: unknown) => (filled(v) && Number.isFinite(num(v)) ? num(v) : undefined);

/** The one payload create_crop receives. Settings and tables of unticked properties are left out. */
export function buildPayload(d: Draft, data: CropSetupData): CreateCropPayload {
  const ticked = data.properties.filter((p) => on(d, p.key));
  const values: Record<string, unknown> = {};
  const tables: Record<string, TableRow[]> = {};
  for (const p of ticked) {
    for (const s of p.settings) {
      if (s.fieldname in d.values) values[s.fieldname] = coerce(s.fieldtype, d.values[s.fieldname]);
    }
    for (const t of p.tables) {
      const rows = (d.tables[t.fieldname] ?? [])
        .map((r) => Object.fromEntries(t.columns.map((c) => [c.fieldname, coerce(c.fieldtype, r[c.fieldname])])))
        .filter((r) => Object.values(r).some((v) => v !== null && v !== "" && v !== 0));
      if (rows.length) tables[t.fieldname] = rows;
    }
  }

  const method = (d.forecast.method || suggestedMethod(d)) as ForecastMethod;
  const forecast: ForecastInput = { method };
  const losses = numberOrUndefined(d.forecast.losses_pct);
  if (losses !== undefined) forecast.losses_pct = losses;
  forecast.samples_correct = d.forecast.samples_correct ? 1 : 0;
  for (const f of METHOD_FIELDS[method]) {
    const v = numberOrUndefined(d.forecast.figures[f]);
    if (v !== undefined) forecast[f] = v;
  }
  if (method !== "Manual") {
    forecast.harvest_pattern = d.forecast.harvest_pattern;
    const weeks = numberOrUndefined(d.forecast.weeks_to_first_harvest);
    if (weeks !== undefined) forecast.weeks_to_first_harvest = weeks;
    const window = numberOrUndefined(d.forecast.harvest_window_weeks);
    if (window !== undefined && d.forecast.harvest_pattern !== "Continuous") forecast.harvest_window_weeks = window;
    const interval = numberOrUndefined(d.forecast.harvest_interval_weeks);
    if (interval !== undefined && d.forecast.harvest_pattern === "Interval") forecast.harvest_interval_weeks = interval;
  }
  if (method === "Tree model") {
    forecast.yield_by_age = d.forecast.yield_by_age
      .map((r) => ({ age_years: num(r.age_years) || 0, kg_per_plant: num(r.kg_per_plant) || 0 }))
      .filter((r) => r.kg_per_plant > 0);
  }

  const varieties: VarietyInput[] = d.varieties
    .filter((v) => v.variety_name.trim())
    .map((v) => {
      const out: VarietyInput = { variety_name: v.variety_name.trim() };
      if (v.item.trim()) out.item = v.item.trim();
      for (const f of METHOD_FIELDS[method]) {
        const n = numberOrUndefined(v.figures[f]);
        if (n !== undefined) out[f] = n;
      }
      return out;
    });

  const crop: CreateCropPayload["crop"] = { crop_name: d.crop_name.trim(), harvest_uom: d.harvest_uom.trim() };
  if (d.category_mode === "new") {
    crop.new_crop_group = { group_name: d.new_category.trim(), parent: d.new_category_parent || null };
  } else {
    crop.crop_group = d.category;
  }
  if (d.product.trim()) crop.product = d.product.trim();
  if (d.color) crop.color = d.color;

  const group: CreateCropPayload["group"] =
    d.group_mode === "existing"
      ? { section: d.section }
      : {
          new: {
            crop_name: d.new_group.crop_name.trim(),
            layout: d.new_group.layout,
            parent_unit_label: d.new_group.parent_unit_label.trim() || null,
            unit_label: d.new_group.unit_label.trim(),
            sub_unit_label: d.new_group.sub_unit_label.trim() || null,
          },
        };

  const payload: CreateCropPayload = {
    crop,
    group,
    properties: Object.fromEntries(data.properties.map((p) => [p.key, on(d, p.key) ? 1 : 0])),
    values,
    tables,
    forecast,
    varieties,
    units: d.where === "now" ? [...d.units] : [],
  };
  if (d.where === "now" && d.units.length && d.first_cycle && canStartCycle(d, data)) {
    payload.first_cycle = { start_date: d.cycle_start, status: d.cycle_status };
    const variety = d.cycle_variety || (varieties.length === 1 ? varieties[0].variety_name : "");
    if (variety) payload.first_cycle.variety = variety;
  }
  return payload;
}
