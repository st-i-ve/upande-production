import "@testing-library/jest-dom/vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderPage } from "./helpers";
import type { Crop } from "@/lib/api";

vi.mock("@/lib/drymatter-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/drymatter-api")>()),
  listDryMatterTests: vi.fn(),
  saveDryMatterTest: vi.fn(),
  listDryMatterDue: vi.fn(),
  listDryMatterMethods: vi.fn(),
}));
vi.mock("@/lib/api", async (orig) => ({ ...(await orig<typeof import("@/lib/api")>()), listUnits: vi.fn() }));
import * as api from "@/lib/api";
import { listDryMatterDue, listDryMatterMethods, listDryMatterTests, saveDryMatterTest, weightsPct } from "@/lib/drymatter-api";
import { viewAllowed } from "@/lib/nav";
import { DryMatterTests } from "@/pages/fruits-vegetables/DryMatterTests";

const list = vi.mocked(listDryMatterTests);
const save = vi.mocked(saveDryMatterTest);
const dueList = vi.mocked(listDryMatterDue);
const potatoes: Crop = {
  name: "Potatoes", crop_key: "potatoes", accent_color: "#a60", icon_key: "vegetables", unit_label: "Block",
  parent_unit_label: "Farm", sub_unit_label: "", yield_uom: "Kg", dry_matter_testing: 1, dry_matter_on: "Tuber", dry_matter_target_pct: 20,
};
const test = (name: string, avg: number, ready: boolean) => ({
  name, unit: "Block A", variety: "Shangi", test_date: "2026-10-12", avg_pct: avg, target_pct: 20, ready, stage: "Bulking",
  samples: [{ sample_no: 1, dry_matter_pct: avg }, { sample_no: 2, dry_matter_pct: avg }],
});

describe("DryMatterTests", () => {
  beforeEach(() => {
    list.mockReset().mockResolvedValue({ rows: [test("DMT-1", 21.5, true), test("DMT-2", 18, false)] });
    save.mockReset().mockResolvedValue({ name: "DMT-3", avg_pct: 21, ready: true });
    dueList.mockReset().mockResolvedValue({
      retest_days: 7, counts: { due: 1, recent: 1, not_yet: 1 },
      rows: [
        { unit: "Block A", cycle: "C1", variety: "Shangi", stage: "Bulking", from_stage: "Tuber initiation", on: "Tuber", target_pct: 20, state: "due", last_test: "2026-10-12", days_since: 14, last_pct: 21.5, next_due: "2026-10-19" },
        { unit: "Block B", cycle: "C2", variety: "Red Creole", stage: "Bulb bulking", from_stage: "Bulb bulking", on: "Bulb", target_pct: 11, state: "recent", last_test: "2026-10-26", days_since: 2, last_pct: 9.4, next_due: "2026-11-02" },
        { unit: "Block C", cycle: "C3", variety: "Gloria F1", stage: "Vegetative", from_stage: "Head formation", on: "Head", target_pct: 8, state: "not_yet", last_test: null, days_since: null, last_pct: null, next_due: null },
      ],
    } as never);
    vi.mocked(listDryMatterMethods).mockReset().mockResolvedValue({ methods: [], default: null });
    vi.mocked(api.listUnits).mockReset().mockResolvedValue({ units: [{ name: "Block A", is_group: 0 }] } as never);
  });

  it("lists tests with their average and a ready badge", async () => {
    renderPage(<DryMatterTests />, {}, potatoes);
    const row = await screen.findByTestId("dm-row-DMT-1");
    expect(row).toHaveTextContent("21.5%");
    expect(row).toHaveTextContent("Ready to pick");
    expect(screen.getByTestId("dm-row-DMT-2")).toHaveTextContent("Not yet");
  });

  it("shows the stage on each test and which blocks are due for sampling", async () => {
    renderPage(<DryMatterTests />, {}, potatoes);
    expect(await screen.findByTestId("dm-stage-DMT-1")).toHaveTextContent("Bulking");
    const a = screen.getByTestId("due-row-Block A");
    expect(a).toHaveTextContent("Tuber initiation");
    expect(a).toHaveTextContent("Due, last test 14 d ago");
    expect(screen.getByTestId("due-row-Block B")).toHaveTextContent("Tested 2 d ago");
    const c = screen.getByTestId("due-row-Block C");
    expect(c).toHaveTextContent("Not yet at Head formation");
    expect(c.querySelector("button")).toBeNull(); // nothing to record before the sampling stage
  });

  it("takes the target from the variety of the chosen block", async () => {
    renderPage(<DryMatterTests />, {}, potatoes);
    fireEvent.click(await screen.findByRole("button", { name: "Record a test for Block B" }));
    fireEvent.change(await screen.findByLabelText("Sample 1 dry matter"), { target: { value: "12" } });
    expect(screen.getByTestId("dmt-variety")).toHaveTextContent("Red Creole");
    expect(screen.getByTestId("dmt-average")).toHaveTextContent("target 11%");
    expect(screen.getByTestId("dmt-average")).toHaveTextContent("Ready to pick");
  });

  it("averages the samples live and saves them", async () => {
    renderPage(<DryMatterTests />, {}, potatoes);
    await screen.findByTestId("dm-row-DMT-1");
    fireEvent.click(screen.getByRole("button", { name: "Record a test" }));
    fireEvent.change(await screen.findByLabelText("Sample 1 dry matter"), { target: { value: "22" } });
    fireEvent.change(screen.getByLabelText("Sample 2 dry matter"), { target: { value: "20" } });
    const avg = screen.getByTestId("dmt-average");
    expect(avg).toHaveTextContent("21.0%");
    expect(avg).toHaveTextContent("Ready to pick");
    expect(screen.getByRole("button", { name: "Save test" })).toBeDisabled(); // no unit yet
  });

  it("computes the % from the weights the way the server does", () => {
    expect(weightsPct(100, 22)).toBe(22);
    expect(weightsPct(110, 32, 10)).toBe(22);
    expect(weightsPct(80, 20)).toBe(25);
    expect(weightsPct(20, 30)).toBeNull();
    expect(weightsPct(null, 20)).toBeNull();
    expect(weightsPct(10, 5, 12)).toBeNull();
  });

  it("records with the oven method: wet and dry weights in, % computed, the method sent", async () => {
    vi.mocked(listDryMatterMethods).mockResolvedValue({
      methods: [
        { name: "m-oven", method_name: "Oven drying", sampling_type: "Test DM", calculation: "Wet and dry weights", result_uom: "%", instrument: null },
        { name: "m-direct", method_name: "Direct reading", sampling_type: "Test DM", calculation: "Direct value", result_uom: "%", instrument: "Test meter" },
      ],
      default: "m-direct",
    });
    vi.mocked(api.listUnits).mockResolvedValue({ units: [{ name: "Block A", is_group: 0 }, { name: "Block B", is_group: 0 }] } as never);
    renderPage(<DryMatterTests />, {}, potatoes);
    fireEvent.click(await screen.findByRole("button", { name: "Record a test for Block A" }));
    // the farm's default first: a direct reading, entered as a %
    expect(await screen.findByLabelText("Sample 1 dry matter")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Direct reading" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("dmt-method")).toHaveTextContent("Test meter");
    fireEvent.click(screen.getByRole("radio", { name: "Oven drying" }));
    expect(screen.queryByLabelText("Sample 1 dry matter")).toBeNull();
    fireEvent.change(screen.getByLabelText("Sample 1 wet weight"), { target: { value: "100" } });
    fireEvent.change(screen.getByLabelText("Sample 1 dry weight"), { target: { value: "22" } });
    fireEvent.change(screen.getByLabelText("Sample 2 wet weight"), { target: { value: "80" } });
    fireEvent.change(screen.getByLabelText("Sample 2 dry weight"), { target: { value: "20" } });
    expect(screen.getByTestId("dmt-computed-1")).toHaveTextContent("22.0%");
    expect(screen.getByTestId("dmt-computed-2")).toHaveTextContent("25.0%");
    expect(screen.getByTestId("dmt-average")).toHaveTextContent("23.5%");
    fireEvent.click(screen.getByRole("button", { name: "Save test" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    expect(save.mock.calls[0][0]).toMatchObject({
      unit: "Block A",
      sampling_method: "m-oven",
      samples: [{ sample_no: 1, fresh_g: 100, dry_g: 22 }, { sample_no: 2, fresh_g: 80, dry_g: 20 }],
    });
  });

  it("follows the block's own default method", async () => {
    vi.mocked(listDryMatterMethods).mockResolvedValue({
      methods: [
        { name: "m-oven", method_name: "Oven drying", sampling_type: "Test DM", calculation: "Wet and dry weights", result_uom: "%", instrument: null },
        { name: "m-direct", method_name: "Direct reading", sampling_type: "Test DM", calculation: "Direct value", result_uom: "%", instrument: null },
      ],
      default: "m-direct",
    });
    const base = await dueList.getMockImplementation()?.("Potatoes");
    const rows = (base as { rows: object[] }).rows.map((r, i) => (i === 0 ? { ...r, sampling_method: "m-oven" } : r));
    dueList.mockResolvedValue({ ...(base as object), rows } as never);
    renderPage(<DryMatterTests />, {}, potatoes);
    fireEvent.click(await screen.findByRole("button", { name: "Record a test for Block A" }));
    expect(await screen.findByLabelText("Sample 1 wet weight")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Oven drying" })).toHaveAttribute("aria-checked", "true");
  });

  it("shows each test's method", async () => {
    vi.mocked(listDryMatterMethods).mockResolvedValue({
      methods: [{ name: "m-oven", method_name: "Oven drying", sampling_type: "Test DM", calculation: "Wet and dry weights", result_uom: "%", instrument: null }],
      default: "m-oven",
    });
    list.mockResolvedValue({ rows: [{ ...test("DMT-1", 21.5, true), sampling_method: "m-oven" }, test("DMT-2", 18, false)] } as never);
    renderPage(<DryMatterTests />, {}, potatoes);
    expect(await screen.findByTestId("dm-method-DMT-1")).toHaveTextContent("Oven drying");
    expect(screen.getByTestId("dm-method-DMT-2")).toHaveTextContent("—");
  });

  it("is only offered for sample-based dry matter testing", () => {
    const sec = (o: object) => ({ name: "Test Section A", crop_key: "test-a", layout: "fields", ...o }) as never;
    expect(viewAllowed("dry-matter-tests", sec({ properties: { dry_matter_testing: 1 }, dry_matter_method: "Samples" }))).toBe(true);
    expect(viewAllowed("dry-matter-tests", sec({ properties: { dry_matter_testing: 0 } }))).toBe(false);
    expect(viewAllowed("dry-matter-tests", sec({ properties: { dry_matter_testing: 1 }, dry_matter_method: "Tagged fruit" }))).toBe(false);
    expect(viewAllowed("dry-matter", sec({ properties: { dry_matter_testing: 1 }, dry_matter_method: "Tagged fruit" }))).toBe(true);
    void waitFor;
  });
});
