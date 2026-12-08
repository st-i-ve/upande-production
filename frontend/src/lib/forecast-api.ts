import { call, type Envelope } from "@/lib/frappe";

/**
 * Forecast methods (Settings, Forecast) and the generated forecasts (Forecast page review).
 * Server: upande_production/api/forecast.py. Methods are named by their arithmetic, never by a crop.
 */
export const FORECAST_METHODS = ["Tree model", "Per hectare", "Per plant", "Per cut", "Manual"] as const;
export type ForecastMethod = (typeof FORECAST_METHODS)[number];

export interface MethodAvailability {
  method: ForecastMethod;
  /** What the method lacks for this crop or variety; null when it can run. */
  missing: string | null;
}

export interface VarietyForecast {
  name: string;
  variety_name: string;
  /** The variety's override; null = as the crop. */
  method: ForecastMethod | null;
  methods: MethodAvailability[];
}

export interface CropForecastRow {
  name: string;
  crop_name: string;
  section: string | null;
  /** The crop's own pick; null = the default its data points to. */
  method: ForecastMethod | null;
  default_method: ForecastMethod;
  effective_method: ForecastMethod;
  methods: MethodAvailability[];
  unit: string | null;
  container: string | null;
  weighed: boolean;
  content_per_container: number | null;
  losses_pct: number;
  samples_correct: 0 | 1;
  varieties: VarietyForecast[];
}

export interface ForecastMatrix {
  sections: { name: string | null; crops: CropForecastRow[] }[];
  methods: ForecastMethod[];
  can_edit: boolean;
}

export interface ForecastWeekRow {
  week_start: string;
  iso_week?: number | null;
  generated_qty: number;
  overridden: 0 | 1;
  override_qty: number;
  note: string;
  /** The effective figure: the override when set, else the generated figure. */
  expected_qty: number;
}

export interface ReviewForecast {
  name: string;
  unit: string;
  farm: string | null;
  field_crop: string | null;
  cycle: string | null;
  season: number | null;
  source: string | null;
  method: ForecastMethod | null;
  uom: string | null;
  locked: 0 | 1;
  basis: string;
  generated_on: string | null;
  total_expected: number;
  weeks: ForecastWeekRow[];
}

export interface RegenerateResult {
  written: number;
  locked: number;
  skipped: { cycle: string; unit: string; method: string; reason: string }[];
  by_method: Record<string, number>;
}

const fc = <T,>(name: string, args?: Record<string, unknown>): Promise<Envelope<T>> => call<T>("upande_production.api.forecast." + name, args);

export const forecastMatrix = () => fc<ForecastMatrix>("forecast_matrix");
export const saveCropForecast = (fieldCrop: string, data: { method?: ForecastMethod | null; losses_pct?: number; samples_correct?: 0 | 1 }) =>
  fc<CropForecastRow>("save_crop_forecast", { field_crop: fieldCrop, data: JSON.stringify(data) });
export const saveVarietyForecast = (variety: string, method: ForecastMethod | null) =>
  fc<{ name: string; method: ForecastMethod | null }>("save_variety_forecast", { variety, method: method ?? "" });
export const regenerateForecast = (crop: string, farm?: string, block?: string) =>
  fc<RegenerateResult>("regenerate", { crop, farm: farm || "", block: block || "" });
export const forecastReview = (crop: string, farm?: string, block?: string) =>
  fc<{ forecasts: ReviewForecast[]; can_edit: boolean }>("forecast_review", { crop, farm: farm || "", block: block || "" });
export const saveForecastWeeks = (name: string, weeks: Pick<ForecastWeekRow, "week_start" | "overridden" | "override_qty" | "note">[]) =>
  fc<{ name: string; total_expected: number; weeks: ForecastWeekRow[] }>("save_forecast_weeks", { name, weeks: JSON.stringify(weeks) });
export const setForecastLock = (name: string, locked: boolean) => fc<{ name: string; locked: 0 | 1 }>("set_forecast_lock", { name, locked: locked ? 1 : 0 });
