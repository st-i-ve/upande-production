import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/Toast";
import { SplitUnitDialog } from "@/components/blocks/SplitUnitDialog";
import { MergeUnitsDialog } from "@/components/blocks/MergeUnitsDialog";
import * as setup from "@/lib/cycle-setup-api";

vi.mock("@/lib/cycle-setup-api", async (orig) => ({
  ...(await orig<typeof setup>()),
  unitChangeInfo: vi.fn(),
  splitUnit: vi.fn(),
  mergeUnits: vi.fn(),
  resubmitUnitChange: vi.fn(),
}));

const info: setup.UnitChangeInfo = {
  unit: "B1", crop: "Fruits", farm: "Main", unit_type: "Block", parent: null, is_group: 0, area_ha: 6, plant_count: 600, status: "Active",
  children: [],
  cycles: [{ name: "CYC-1", unit: "B1", variety: "Hass", status: "Active", current_stage: "Fruit set", area_ha: 6, plant_count: 600 }],
  candidates: [
    { name: "B2", area_ha: 3, plant_count: 300, status: "Active", is_group: 0 },
    { name: "B3", area_ha: 1, plant_count: 100, status: "Active", is_group: 0 },
  ],
  tolerance_pct: 0.5,
  pending: null,
};

const wrap = (ui: React.ReactElement) => render(<ToastProvider>{ui}</ToastProvider>);
const go = (name: RegExp | string) => screen.getByRole("button", { name });

function fillSplit(a: [string, string, string], b: [string, string, string]) {
  for (const [i, v] of [a, b].entries()) {
    fireEvent.change(screen.getByLabelText(`Name of new unit ${i + 1}`), { target: { value: v[0] } });
    fireEvent.change(screen.getByLabelText(`Area of new unit ${i + 1} (ha)`), { target: { value: v[1] } });
    fireEvent.change(screen.getByLabelText(`Plants of new unit ${i + 1}`), { target: { value: v[2] } });
  }
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "New irrigation line" } });
}

describe("SplitUnitDialog", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.mocked(setup.unitChangeInfo).mockReset().mockResolvedValue(info);
    vi.mocked(setup.splitUnit).mockReset().mockResolvedValue({ request: "CCR-1", pending: true });
    vi.mocked(setup.resubmitUnitChange).mockReset().mockResolvedValue({ request: "CCR-1", pending: true });
  });

  it("shows the unit and its running cycles", async () => {
    wrap(<SplitUnitDialog unit="B1" isManager onClose={() => {}} onDone={() => {}} />);
    expect(await screen.findByTestId("split-source")).toHaveTextContent("6");
    expect(screen.getByText(/CYC-1/)).toBeInTheDocument();
    expect(go("Close and reopen")).toHaveAttribute("aria-pressed", "true");
  });

  it("holds the split until the areas and plants add up", async () => {
    wrap(<SplitUnitDialog unit="B1" isManager onClose={() => {}} onDone={() => {}} />);
    await screen.findByTestId("split-source");
    fillSplit(["B1-A", "4", "400"], ["B1-B", "1.5", "200"]);
    expect(go("Split")).toBeDisabled();
    expect(screen.getByTestId("split-totals")).toHaveTextContent(/must add up/);
    fireEvent.change(screen.getByLabelText("Area of new unit 2 (ha)"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("Plants of new unit 2"), { target: { value: "150" } });
    expect(go("Split")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Plants of new unit 2"), { target: { value: "200" } });
    expect(go("Split")).toBeEnabled();
  });

  it("allows rounding within the tolerance", async () => {
    wrap(<SplitUnitDialog unit="B1" isManager onClose={() => {}} onDone={() => {}} />);
    await screen.findByTestId("split-source");
    fillSplit(["B1-A", "4.01", "401"], ["B1-B", "2.01", "201"]);
    expect(go("Split")).toBeEnabled();
  });

  it("needs distinct names", async () => {
    wrap(<SplitUnitDialog unit="B1" isManager onClose={() => {}} onDone={() => {}} />);
    await screen.findByTestId("split-source");
    fillSplit(["Same", "4", "400"], ["same", "2", "200"]);
    expect(go("Split")).toBeDisabled();
    expect(screen.getByText(/its own name/)).toBeInTheDocument();
  });

  it("splits evenly", async () => {
    wrap(<SplitUnitDialog unit="B1" isManager onClose={() => {}} onDone={() => {}} />);
    await screen.findByTestId("split-source");
    fireEvent.click(go("Split evenly"));
    expect(screen.getByLabelText("Area of new unit 1 (ha)")).toHaveValue("3");
    expect(screen.getByLabelText("Plants of new unit 2")).toHaveValue("300");
  });

  it("sends the split with the chosen cycle handling", async () => {
    const onDone = vi.fn();
    wrap(<SplitUnitDialog unit="B1" isManager={false} onClose={() => {}} onDone={onDone} />);
    await screen.findByTestId("split-source");
    fillSplit(["B1-A", "4", "400"], ["B1-B", "2", "200"]);
    fireEvent.click(go("Move to one unit"));
    fireEvent.click(screen.getAllByRole("button", { name: "B1-B" })[0]);
    fireEvent.click(go("Send split request"));
    await waitFor(() =>
      expect(setup.splitUnit).toHaveBeenCalledWith("B1", expect.objectContaining({
        results: [{ unit_name: "B1-A", area_ha: 4, plant_count: 400 }, { unit_name: "B1-B", area_ha: 2, plant_count: 200 }],
        cycles: "move",
        move_to: "B1-B",
        reason: "New irrigation line",
      })),
    );
    await waitFor(() => expect(onDone).toHaveBeenCalled());
  });

  it("places child units", async () => {
    vi.mocked(setup.unitChangeInfo).mockResolvedValue({ ...info, is_group: 1, cycles: [], children: [{ name: "Bed 1", area_ha: 3, plant_count: 300, unit_type: "Bed" }, { name: "Bed 2", area_ha: 3, plant_count: 300, unit_type: "Bed" }] });
    wrap(<SplitUnitDialog unit="B1" isManager onClose={() => {}} onDone={() => {}} />);
    await screen.findByTestId("split-children");
    fillSplit(["B1-A", "3", "300"], ["B1-B", "3", "300"]);
    const group = screen.getByRole("group", { name: "New unit for Bed 2" });
    fireEvent.click(group.querySelectorAll("button")[1]);
    fireEvent.click(go("Split"));
    await waitFor(() => expect(setup.splitUnit).toHaveBeenCalledWith("B1", expect.objectContaining({ children: { "Bed 1": "B1-A", "Bed 2": "B1-B" } })));
  });

  it("shows a server refusal and stays open", async () => {
    vi.mocked(setup.splitUnit).mockResolvedValue({ error: "A unit called B1-A already exists." } as never);
    const onClose = vi.fn();
    wrap(<SplitUnitDialog unit="B1" isManager onClose={onClose} onDone={() => {}} />);
    await screen.findByTestId("split-source");
    fillSplit(["B1-A", "4", "400"], ["B1-B", "2", "200"]);
    fireEvent.click(go("Split"));
    expect(await screen.findByText("A unit called B1-A already exists.")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("refuses a second change while one is waiting", async () => {
    vi.mocked(setup.unitChangeInfo).mockResolvedValue({ ...info, pending: "CCR-7" });
    wrap(<SplitUnitDialog unit="B1" isManager onClose={() => {}} onDone={() => {}} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("CCR-7");
    fillSplit(["B1-A", "4", "400"], ["B1-B", "2", "200"]);
    expect(go("Split")).toBeDisabled();
  });

  it("resubmits a sent-back split with its values", async () => {
    const request = {
      name: "CCR-3", cycle: null, unit: "B1", action: "Split unit", status: "Sent Back", reason: "Old reason", changes: {},
      requested_by: "sup@x", reviewed_by: null, reviewed_at: null, review_note: "Fix", stale: 0, creation: "", crop: "Fruits", cycle_title: null,
      effective_date: "2026-12-01",
      payload: { cycles: "proportional", move_to: null, children: {} },
      units: [
        { role: "Source", unit: "B1", unit_name: "B1", area_ha: 6, plant_count: 600 },
        { role: "Result", unit: null, unit_name: "B1-X", area_ha: 5, plant_count: 500 },
        { role: "Result", unit: null, unit_name: "B1-Y", area_ha: 2, plant_count: 100 },
      ],
    } as unknown as setup.CycleChangeRequest;
    vi.mocked(setup.unitChangeInfo).mockResolvedValue({ ...info, pending: "CCR-3" });
    wrap(<SplitUnitDialog unit="B1" isManager={false} request={request} onClose={() => {}} onDone={() => {}} />);
    await screen.findByTestId("split-source");
    expect(screen.getByLabelText("Name of new unit 1")).toHaveValue("B1-X");
    expect(go("Split by share")).toHaveAttribute("aria-pressed", "true");
    expect(go("Resubmit")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Area of new unit 1 (ha)"), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText("Plants of new unit 1"), { target: { value: "500" } });
    fireEvent.click(go("Resubmit"));
    await waitFor(() => expect(setup.resubmitUnitChange).toHaveBeenCalledWith("CCR-3", expect.objectContaining({ cycles: "proportional" }), "Old reason"));
    expect(setup.splitUnit).not.toHaveBeenCalled();
  });
});

describe("MergeUnitsDialog", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.mocked(setup.unitChangeInfo).mockReset().mockResolvedValue(info);
    vi.mocked(setup.mergeUnits).mockReset().mockResolvedValue({ request: "CCR-2", units: ["B123"], retired: ["B1", "B2"] });
  });

  it("adds up the units picked", async () => {
    wrap(<MergeUnitsDialog unit="B1" isManager onClose={() => {}} onDone={() => {}} />);
    expect(await screen.findByTestId("merge-totals")).toHaveTextContent("6");
    fireEvent.click(screen.getByRole("button", { name: /B2/ }));
    fireEvent.click(screen.getByRole("button", { name: /B3/ }));
    expect(screen.getByTestId("merge-totals")).toHaveTextContent(/10.*1,?000 plants.*3 units/);
  });

  it("needs another unit, a name and a reason", async () => {
    wrap(<MergeUnitsDialog unit="B1" isManager onClose={() => {}} onDone={() => {}} />);
    await screen.findByTestId("merge-totals");
    expect(go("Merge")).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: /B2/ }));
    fireEvent.change(screen.getByLabelText("Name of the new unit"), { target: { value: "B12" } });
    expect(go("Merge")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "One pivot" } });
    expect(go("Merge")).toBeEnabled();
  });

  it("merges at once for a manager", async () => {
    const onDone = vi.fn();
    wrap(<MergeUnitsDialog unit="B1" isManager onClose={() => {}} onDone={onDone} />);
    await screen.findByTestId("merge-totals");
    fireEvent.click(screen.getByRole("button", { name: /B2/ }));
    fireEvent.change(screen.getByLabelText("Name of the new unit"), { target: { value: "B12" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "One pivot" } });
    fireEvent.click(go("Move to one unit"));
    fireEvent.click(go("Merge"));
    await waitFor(() =>
      expect(setup.mergeUnits).toHaveBeenCalledWith(["B1", "B2"], expect.objectContaining({ unit_name: "B12", cycles: "move", reason: "One pivot" })),
    );
    await waitFor(() => expect(onDone).toHaveBeenCalled());
  });

  it("says when there is nothing to merge with", async () => {
    vi.mocked(setup.unitChangeInfo).mockResolvedValue({ ...info, candidates: [] });
    wrap(<MergeUnitsDialog unit="B1" isManager={false} onClose={() => {}} onDone={() => {}} />);
    expect(await screen.findByText(/No other block of this farm/)).toBeInTheDocument();
    expect(go("Send merge request")).toBeDisabled();
  });
});
