import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ProtocolsList, laterValue, outOfOrder, patchLater, type OpOption, type ProtocolActions } from "@/components/settings/ProtocolsList";
import type { ProtocolFamily, ProtocolVersion } from "@/lib/protocols-api";

const operations: OpOption[] = [
  { value: "OP-CAP", label: "Land clearing", type: "Capital" },
  { value: "OP-DRIP", label: "Drip lines", type: "Capital" },
  { value: "OP-SPRAY", label: "Spraying", type: "Cultural" },
  { value: "OP-PRUNE", label: "Pruning", type: "Key activity" },
];

const version = (over: Partial<ProtocolVersion> = {}): ProtocolVersion => ({
  name: "Season v2", protocol_name: "Season v2", crop: "Avocado", item: null, version: 2, version_status: "Draft",
  protocol_family: "Season", previous_version: "Season", submitted_by: null, submitted_at: null, approved_by: null,
  approved_at: null, review_note: null,
  harvest_pattern: "Interval", harvest_interval_weeks: 8, is_flowering: 1, weeks_to_first_flowering: 20,
  weeks_flowering_to_harvest: 30, plants_per_m2: 0.01,
  key_activities: [
    { operation: "OP-PRUNE", week: 10, repeats: "Every cycle", planned_qty: null, description: null },
    { operation: "OP-SPRAY", week: 4, repeats: "Every cycle", planned_qty: null, description: null },
  ],
  cultural_activities: [
    { operation: "OP-SPRAY", schedule: "Interval", interval_weeks: 2, establishment_period_weeks: 6, pre_harvest_interval_days: 14, planned_qty: null, description: null },
  ],
  ...over,
});
const family = (v: ProtocolVersion): ProtocolFamily => ({
  family: "Season", label: "Season", crop: "Avocado", item: null, active: null, has_pending: false, versions: [v],
});
const actions = (): ProtocolActions => ({ newVersion: vi.fn(), submit: vi.fn(), approve: vi.fn(), sendBack: vi.fn(), retire: vi.fn(), unretire: vi.fn(), saveDraft: vi.fn() });

function open(v = version(), a = actions()) {
  render(<ProtocolsList families={[family(v)]} operations={operations} canPlan canManage actions={a} />);
  fireEvent.click(screen.getByRole("button", { name: /Season/ }));
  return a;
}

describe("ProtocolsList", () => {
  it("a manager retires the Active version with a required reason", () => {
    const v = version({ version_status: "Active" });
    const a = actions();
    render(<ProtocolsList families={[{ ...family(v), active: v.name }]} operations={operations} canPlan canManage actions={a} />);
    fireEvent.click(screen.getByRole("button", { name: /Season/ }));
    fireEvent.click(screen.getByRole("button", { name: "Retire Season v2" }));
    const confirm = screen.getByRole("button", { name: "Retire" });
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Reason for retiring"), { target: { value: "Replaced by drip programme" } });
    fireEvent.click(confirm);
    expect(a.retire).toHaveBeenCalledWith(v, "Replaced by drip programme");
  });

  it("no Retire while a version is in progress, and none for supervisors", () => {
    const v = version({ version_status: "Active" });
    const draft = version({ name: "Season v3", version: 3 });
    render(<ProtocolsList families={[{ ...family(v), active: v.name, versions: [draft, v] }]} operations={operations} canPlan canManage actions={actions()} />);
    fireEvent.click(screen.getByRole("button", { name: /Season/ }));
    expect(screen.queryByRole("button", { name: /^Retire/ })).toBeNull();
  });

  it("a Retired version shows its reason and can be un-retired", () => {
    const v = version({ version_status: "Retired", retire_reason: "Crop dropped" });
    const a = open(v);
    expect(screen.getByTestId("retire-reason")).toHaveTextContent("Crop dropped");
    fireEvent.click(screen.getByRole("button", { name: "Un-retire Season v2" }));
    expect(a.unretire).toHaveBeenCalledWith(v);
  });

  it("shows the two sections, the key hint and the variety template", () => {
    open();
    for (const t of ["Key activities", "Cultural activities"]) expect(screen.getByRole("region", { name: t })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Capital activities" })).toBeNull();
    expect(screen.getByText(/^List key activities in the order of their week\. Week 1 is the planting week; 0 or less is before planting/)).toBeInTheDocument();
    expect(within(screen.getByTestId("protocol-template")).getByText("Interval")).toBeInTheDocument();
  });

  it("template strip shows weeks to maturity and the flowering pattern, not re-flower", () => {
    open(version({
      weeks_to_reflower_after_harvest: 12, weeks_to_maturity: 130, flowering_pattern: "Seasonal",
      flowering_seasons: [{ season_name: "Main", start_month: "August" }, { season_name: "Off-season", start_month: "February" }],
    }));
    const t = within(screen.getByTestId("protocol-template"));
    expect(t.getByText("Weeks to maturity")).toBeInTheDocument();
    expect(t.getByText("130")).toBeInTheDocument();
    expect(t.getByText("Main (August), Off-season (February)")).toBeInTheDocument();
    expect(t.queryByText("Weeks to re-flower")).toBeNull();
  });

  it("shows the variety's flushes, yield and grades, and the farm's beds, lighting, split and feeding", () => {
    open(version({
      growing_cycle_type: "Perennial - distinct flushes", total_flushes: 3, stems_per_cut: 1.5,
      flushes: [{ flush_number: 1, weeks_after_first_flush: 0, stems_per_plant: 3 }, { flush_number: 2, weeks_after_first_flush: 12, stems_per_plant: 4.5 }],
      grade_mix: [{ grade: "80cm", share_pct: 40 }, { grade: "70cm", share_pct: 60 }],
      farm: "Kariki Nanyuki", net_bed_m2: 30, lighting_hours_wet: 4, lighting_window: "22:00-02:00",
      harvest_split: [{ week: 15, share_pct: 40 }, { week: 16, share_pct: 60 }],
      feeding_programme: [{ cycle: "First cycle", week_from: 1, week_to: 6, stage: null, ec: 1.6, ph: 6, irrigation_dry: 30, irrigation_wet: 15,
        irrigation_unit: "m3 per block", base_feeding: "CAN 2 kg", foliar: null, drench_spray: null, pre_harvest_interval_days: null }],
      feeding_source: { label: "Carzan · Kariki Nanyuki", url: "/nutrition_app#/fertigation?open=Fertigation%20Programme/abc" },
    }));
    const t = within(screen.getByTestId("protocol-template"));
    expect(t.getByText("Perennial - distinct flushes")).toBeInTheDocument();
    expect(t.getByText("3 · 4.5")).toBeInTheDocument();
    expect(t.getByText("80cm 40% · 70cm 60%")).toBeInTheDocument();
    const p = within(screen.getByTestId("protocol-practice"));
    expect(p.getByText("Kariki Nanyuki")).toBeInTheDocument();
    expect(p.getByText("4 h/night")).toBeInTheDocument();
    expect(p.getByText("wk 15: 40% · wk 16: 60%")).toBeInTheDocument();
    const feed = within(p.getByRole("region", { name: "Feeding and irrigation programme" }));
    expect(feed.getByText("1–6")).toBeInTheDocument();
    expect(feed.getByText("CAN 2 kg")).toBeInTheDocument();
    // the feeding is crop nutrition's: it links to where it is edited
    expect(feed.getByRole("link", { name: "Carzan · Kariki Nanyuki" })).toHaveAttribute("href", "/nutrition_app#/fertigation?open=Fertigation%20Programme/abc");
  });

  it("no practice block when a protocol has none", () => {
    open();
    expect(screen.queryByTestId("protocol-practice")).toBeNull();
  });

  it("template strip shows an interval flowering pattern", () => {
    open(version({ weeks_to_maturity: 30, flowering_pattern: "Interval", flowering_interval_weeks: 4 }));
    expect(within(screen.getByTestId("protocol-template")).getByText("Every 4 weeks")).toBeInTheDocument();
  });

  it("interval weeks disabled for as needed", () => {
    open();
    const interval = screen.getByLabelText("Interval weeks for Spraying") as HTMLInputElement;
    expect(interval).toBeEnabled();
    expect(interval).toHaveValue(2);
    fireEvent.click(screen.getByRole("combobox", { name: "Schedule for Spraying" }));
    fireEvent.click(screen.getByRole("option", { name: "As needed" }));
    expect(screen.getByLabelText("Interval weeks for Spraying")).toBeDisabled();
    expect(screen.getByLabelText("Interval weeks for Spraying")).toHaveValue(null);
  });

  it("occurrences column: empty means until the cycle ends, editable", () => {
    open();
    expect(screen.getByText("Occurrences")).toBeInTheDocument();
    const occ = screen.getByLabelText("Occurrences for Spraying") as HTMLInputElement;
    expect(occ).toHaveValue(null);
    fireEvent.change(occ, { target: { value: "4" } });
    expect(screen.getByLabelText("Occurrences for Spraying")).toHaveValue(4);
  });

  it("out of order week highlighted", () => {
    expect(outOfOrder(version().key_activities)).toEqual(new Set([1]));
    open();
    expect(screen.getByTestId("key-row-1")).toHaveAttribute("data-out-of-order", "true");
    expect(screen.getByTestId("key-row-0")).not.toHaveAttribute("data-out-of-order");
    expect(screen.getByRole("alert")).toHaveTextContent(/order of their week/);
    fireEvent.change(screen.getByLabelText("Week for Spraying"), { target: { value: "12" } });
    expect(screen.getByTestId("key-row-1")).not.toHaveAttribute("data-out-of-order");
  });

  it("saves both tables on Save draft", () => {
    const a = open();
    fireEvent.change(screen.getByLabelText("Week for Spraying"), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    const [, tables] = vi.mocked(a.saveDraft).mock.calls[0];
    expect(tables).not.toHaveProperty("capital_activities");
    expect(tables.key_activities).toHaveLength(2);
    expect(tables.cultural_activities).toHaveLength(1);
  });

  it("edits Per week on a cultural row and saves it; read mode shows 3× / week", () => {
    const a = open(version({ cultural_activities: [{ operation: "OP-SPRAY", schedule: "Interval", interval_weeks: 2, times_per_week: 3, establishment_period_weeks: 6, pre_harvest_interval_days: 14, planned_qty: null, description: null }] }));
    expect(screen.getByLabelText("Times per week for Spraying")).toHaveValue(3);
    fireEvent.change(screen.getByLabelText("Times per week for Spraying"), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    expect(vi.mocked(a.saveDraft).mock.calls[0][1].cultural_activities[0].times_per_week).toBe(4);
  });

  it("a new cultural row defaults to once a week; Active versions read 3× / week", () => {
    open();
    fireEvent.click(screen.getByRole("button", { name: "Add row to Cultural activities" }));
    expect(screen.getAllByLabelText(/Times per week for/)[1]).toHaveValue(1);
  });

  it("shows Per week read-only on an Active version", () => {
    open(version({ version_status: "Active", cultural_activities: [{ operation: "OP-SPRAY", schedule: "Interval", interval_weeks: 1, times_per_week: 3, establishment_period_weeks: 0, pre_harvest_interval_days: 0, planned_qty: null, description: null }] }));
    expect(screen.getByText("Per week")).toBeInTheDocument();
    expect(screen.getByText("3× / week")).toBeInTheDocument();
  });

  it("key rows take a week in later cycles; empty means the same week, first-cycle-only rows have none", () => {
    const a = open(version({ key_activities: [
      { operation: "OP-SPRAY", week: -2, repeats: "First cycle only", planned_qty: null, description: null },
      { operation: "OP-PRUNE", week: 22, later_cycle_week: 0, repeats: "Every cycle", planned_qty: null, description: null },
    ] }));
    expect(screen.queryByLabelText("Week in later cycles for Spraying")).toBeNull();
    expect(screen.getByTestId("key-row-0")).not.toHaveAttribute("data-out-of-order");
    const later = screen.getByLabelText("Week in later cycles for Pruning") as HTMLInputElement;
    expect(later).toHaveValue(null);
    expect(later).toHaveAttribute("placeholder", "22");
    fireEvent.change(later, { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    expect(vi.mocked(a.saveDraft).mock.calls[0][1].key_activities[1].later_cycle_week).toBe(20);
  });

  it("cultural rows take an establishment and occurrences for later cycles", () => {
    const a = open();
    const est = screen.getByLabelText("Establishment weeks in later cycles for Spraying") as HTMLInputElement;
    expect(est).toHaveValue(null);
    fireEvent.change(est, { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    const row = vi.mocked(a.saveDraft).mock.calls[0][1].cultural_activities[0];
    expect([row.later_cycle_establishment_weeks, row.later_cycle_occurrences ?? null, row.later_cycle_timing]).toEqual([2, null, 0]);
  });

  it("a typed 0 in a later-cycle field counts; the other keeps the first-cycle value", () => {
    const r = version().cultural_activities[0];
    expect(laterValue(r, "later_cycle_establishment_weeks")).toBeNull();
    expect(laterValue({ ...r, later_cycle_establishment_weeks: 0 }, "later_cycle_establishment_weeks")).toBeNull();
    const zero = patchLater({ ...r, occurrences: 4 }, "later_cycle_establishment_weeks", 0);
    expect(zero).toEqual({ later_cycle_timing: 1, later_cycle_establishment_weeks: 0, later_cycle_occurrences: 4 });
    const z = { ...r, ...zero };
    expect(laterValue(z, "later_cycle_establishment_weeks")).toBe(0);
    expect(patchLater(z, "later_cycle_establishment_weeks", 3)).toEqual(
      { later_cycle_timing: 0, later_cycle_establishment_weeks: 3, later_cycle_occurrences: 4 });
    expect(patchLater({ ...r, later_cycle_establishment_weeks: 3 }, "later_cycle_establishment_weeks", null)).toEqual(
      { later_cycle_timing: 0, later_cycle_establishment_weeks: null, later_cycle_occurrences: null });
  });

  it("adds a row", () => {
    open();
    fireEvent.click(screen.getByRole("button", { name: "Add row to Key activities" }));
    expect(screen.getByTestId("key-row-2")).toBeInTheDocument();
  });

  it("is read-only on an active version", () => {
    open(version({ version_status: "Active" }));
    expect(screen.queryByRole("button", { name: "Save draft" })).toBeNull();
    expect(screen.queryByLabelText("Week for Spraying")).toBeNull();
  });
});
