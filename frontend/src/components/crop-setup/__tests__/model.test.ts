import { describe, expect, it } from "vitest";
import { buildPayload, canStartCycle, emptyDraft, methodMissing, stepProblem, stepsFor, suggestedMethod, type Draft } from "../model";
import { setupData } from "./fixtures";

const data = setupData();

function draft(over: Partial<Draft> = {}): Draft {
  return {
    ...emptyDraft("2026-12-01"),
    crop_name: "Test Herb",
    category: "Test Category",
    section: "Test Group A",
    ...over,
  };
}

describe("stepsFor", () => {
  it("asks dry matter only when it is ticked", () => {
    expect(stepsFor(draft())).toEqual(["crop", "group", "properties", "harvest", "forecast", "varieties", "where", "review"]);
    expect(stepsFor(draft({ ticks: { dry_matter_testing: 1 } }))).toEqual([
      "crop", "group", "properties", "harvest", "forecast", "drymatter", "varieties", "where", "review",
    ]);
  });
});

describe("stepProblem", () => {
  it("the crop needs a new name, a category and a unit", () => {
    expect(stepProblem("crop", draft(), data)).toBeNull();
    expect(stepProblem("crop", draft({ crop_name: "  " }), data)).toBe("Give the crop a name.");
    expect(stepProblem("crop", draft({ crop_name: "test crop x" }), data)).toMatch(/already exists/);
    expect(stepProblem("crop", draft({ category: "" }), data)).toMatch(/crop category/);
    expect(stepProblem("crop", draft({ category_mode: "new", new_category: "" }), data)).toBe("Name the new crop category.");
    expect(stepProblem("crop", draft({ category_mode: "new", new_category: "test category" }), data)).toMatch(/pick it instead/);
    expect(stepProblem("crop", draft({ category_mode: "new", new_category: "Test Herbs" }), data)).toBeNull();
    expect(stepProblem("crop", draft({ harvest_uom: "" }), data)).toMatch(/unit/);
  });

  it("the crop group is picked, or a new one is named with its unit", () => {
    expect(stepProblem("group", draft({ section: "" }), data)).toMatch(/Choose the crop group/);
    const g = { crop_name: "Test Herbs", layout: "fields" as const, parent_unit_label: "", unit_label: "Bed", sub_unit_label: "" };
    expect(stepProblem("group", draft({ group_mode: "new", new_group: g }), data)).toBeNull();
    expect(stepProblem("group", draft({ group_mode: "new", new_group: { ...g, crop_name: "test group a" } }), data)).toMatch(/join it instead/);
    expect(stepProblem("group", draft({ group_mode: "new", new_group: { ...g, unit_label: " " } }), data)).toMatch(/one block/);
  });

  it("the forecast needs a method, sane losses and the weeks between picks", () => {
    expect(stepProblem("forecast", draft(), data)).toMatch(/Choose how/);
    const fc = { ...emptyDraft().forecast, method: "Per hectare" as const };
    expect(stepProblem("forecast", draft({ forecast: fc }), data)).toBeNull();
    expect(stepProblem("forecast", draft({ forecast: { ...fc, losses_pct: "120" } }), data)).toMatch(/Losses/);
    expect(stepProblem("forecast", draft({ forecast: { ...fc, harvest_pattern: "Interval" } }), data)).toMatch(/weeks apart/);
    expect(stepProblem("forecast", draft({ forecast: { ...fc, method: "Tree model" } }), data)).toMatch(/Tree yield model/);
  });

  it("varieties: named, once each, and the method's figures somewhere", () => {
    const fc = { ...emptyDraft().forecast, method: "Per hectare" as const };
    const v = (name: string, figures = {}) => ({ variety_name: name, item: "", figures });
    expect(stepProblem("varieties", draft({ forecast: fc, varieties: [v("A")] }), data)).toMatch(/yield per hectare/i);
    expect(stepProblem("varieties", draft({ forecast: fc, varieties: [v("A", { expected_yield_per_ha: "900" })] }), data)).toBeNull();
    expect(stepProblem("varieties", draft({ forecast: { ...fc, figures: { expected_yield_per_ha: "900" } }, varieties: [v("A")] }), data)).toBeNull();
    expect(stepProblem("varieties", draft({ forecast: fc, varieties: [v("")] }), data)).toMatch(/Add a variety/);
    expect(stepProblem("varieties", draft({ forecast: fc, varieties: [v("", { expected_yield_per_ha: "1" })] }), data)).toBe("Give every variety a name.");
    expect(stepProblem("varieties", draft({ forecast: { ...fc, figures: { expected_yield_per_ha: "1" } }, varieties: [v("A"), v("a")] }), data)).toMatch(/twice/);
    expect(stepProblem("varieties", draft({ forecast: { ...fc, method: "Manual" }, varieties: [v("")] }), data)).toBeNull();
  });

  it("where it grows: blocks and a start date when picked now", () => {
    expect(stepProblem("where", draft(), data)).toBeNull();
    expect(stepProblem("where", draft({ where: "now" }), data)).toMatch(/Pick the blocks/);
    expect(stepProblem("where", draft({ where: "now", units: ["Test Plot 1"], first_cycle: true, cycle_start: "" }), data)).toMatch(/start date/);
  });
});

describe("methods", () => {
  it("are suggested from the ticks", () => {
    expect(suggestedMethod(draft())).toBe("Per hectare");
    expect(suggestedMethod(draft({ ticks: { has_flushes: 1 } }))).toBe("Per cut");
    expect(suggestedMethod(draft({ ticks: { tree_yield_model: 1, has_flushes: 1 } }))).toBe("Tree model");
  });

  it("per cut takes the flushes per planting when the varieties give no count", () => {
    const v = [{ variety_name: "A", item: "", figures: { stems_per_cut: "2" } }];
    const fc = { ...emptyDraft().forecast, method: "Per cut" as const };
    expect(methodMissing("Per cut", draft({ forecast: fc, varieties: v }))).toMatch(/cuts/i);
    expect(methodMissing("Per cut", draft({ forecast: fc, varieties: v, values: { flushes_per_planting: 4 } }))).toBeNull();
    expect(methodMissing("Manual", draft())).toBeNull();
  });
});

describe("buildPayload", () => {
  it("sends the crop, its group, the ticks and only the ticked properties' settings", () => {
    const d = draft({
      product: "Test Herb Item",
      color: "#112233",
      ticks: { uses_crop_cycles: 1, harvested_in_containers: 1 },
      values: { harvest_container: "Crate", content_per_container: "12", irrigation_mm_week: "30" },
      tables: { grades: [{ grade: "A" }] },
      forecast: { ...emptyDraft().forecast, method: "Per hectare", figures: { expected_yield_per_ha: "8000", expected_yield_per_plant: "3" }, losses_pct: "5", weeks_to_first_harvest: "10", harvest_window_weeks: "2" },
      varieties: [
        { variety_name: "Test Basil", item: "", figures: {} },
        { variety_name: "Test Mint", item: "Test Mint Item", figures: { expected_yield_per_ha: "6000" } },
        { variety_name: " ", item: "", figures: {} },
      ],
    });
    const p = buildPayload(d, data);
    expect(p.crop).toEqual({ crop_name: "Test Herb", crop_group: "Test Category", harvest_uom: "Kg", product: "Test Herb Item", color: "#112233" });
    expect(p.group).toEqual({ section: "Test Group A" });
    expect(p.properties).toMatchObject({ uses_crop_cycles: 1, harvested_in_containers: 1, has_irrigation: 0, harvest_grading: 0 });
    expect(p.values).toEqual({ harvest_container: "Crate", content_per_container: 12 }); // irrigation is not ticked
    expect(p.tables).toEqual({}); // nor is grading
    expect(p.forecast).toEqual({
      method: "Per hectare", expected_yield_per_ha: 8000, losses_pct: 5, samples_correct: 0, harvest_pattern: "Once",
      weeks_to_first_harvest: 10, harvest_window_weeks: 2,
    });
    expect(p.varieties).toEqual([
      { variety_name: "Test Basil" },
      { variety_name: "Test Mint", item: "Test Mint Item", expected_yield_per_ha: 6000 },
    ]);
    expect(p.units).toEqual([]);
    expect(p.first_cycle).toBeUndefined();
  });

  it("a new category and a new crop group", () => {
    const p = buildPayload(draft({
      category_mode: "new", new_category: " Test Herbs ", new_category_parent: "Test Category",
      group_mode: "new", new_group: { crop_name: "Test Herb Group", layout: "beds", parent_unit_label: "", unit_label: "House", sub_unit_label: "Bed" },
      forecast: { ...emptyDraft().forecast, method: "Manual" },
    }), data);
    expect(p.crop.new_crop_group).toEqual({ group_name: "Test Herbs", parent: "Test Category" });
    expect(p.crop.crop_group).toBeUndefined();
    expect(p.group).toEqual({ new: { crop_name: "Test Herb Group", layout: "beds", parent_unit_label: null, unit_label: "House", sub_unit_label: "Bed" } });
    expect(p.forecast).toEqual({ method: "Manual", samples_correct: 0 });
  });

  it("a tree model sends its yield by age", () => {
    const p = buildPayload(draft({
      ticks: { tree_yield_model: 1 },
      forecast: { ...emptyDraft().forecast, method: "Tree model", yield_by_age: [{ age_years: "3", kg_per_plant: "10" }, { age_years: "1", kg_per_plant: "" }] },
    }), data);
    expect(p.forecast.yield_by_age).toEqual([{ age_years: 3, kg_per_plant: 10 }]);
  });

  it("blocks now, with a first cycle only where cycles run", () => {
    const base = draft({
      ticks: { uses_crop_cycles: 1 },
      forecast: { ...emptyDraft().forecast, method: "Manual" },
      varieties: [{ variety_name: "Test Basil", item: "", figures: {} }],
      where: "now",
      units: ["Test Plot 1"],
      first_cycle: true,
      cycle_status: "Active",
    });
    expect(buildPayload(base, data).first_cycle).toEqual({ start_date: "2026-12-01", status: "Active", variety: "Test Basil" });
    expect(buildPayload({ ...base, where: "later" }, data)).toMatchObject({ units: [] });
    expect(buildPayload({ ...base, where: "later" }, data).first_cycle).toBeUndefined();
    // Test Group B runs no cycles: the blocks just move
    const b = { ...base, section: "Test Group B" };
    expect(canStartCycle(b, data)).toBe(false);
    expect(buildPayload(b, data).first_cycle).toBeUndefined();
    expect(buildPayload(b, data).units).toEqual(["Test Plot 1"]);
  });
});
