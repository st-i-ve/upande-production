import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/Toast";
import { RecordHarvestDialog } from "@/components/harvest/RecordHarvestDialog";
import * as harvest from "@/lib/harvest-api";

vi.mock("@/lib/harvest-api", async (orig) => ({ ...(await orig<typeof harvest>()), entryOptions: vi.fn(), recordHarvest: vi.fn() }));

const crated: harvest.EntryCycle = {
  cycle: "CYC-1", label: "Hass", container: "Crate", container_label: "crates", content_per_container: 10, weighed: false, harvest_uom: "Kg",
};
const weighed: harvest.EntryCycle = {
  cycle: "CYC-2", label: "Potatoes (Markies)", container: null, container_label: "weighed", content_per_container: null, weighed: true, harvest_uom: "Kg",
};
const options: harvest.EntryOptions = {
  farms: [{ name: "F1", label: "Farm One" }, { name: "F2", label: "Farm Two" }],
  blocks: [
    { name: "B1", label: "Block 1", farm: "F1", cycles: [crated] },
    { name: "B2", label: "Block 2", farm: "F2", cycles: [weighed] },
    { name: "B3", label: "Block 3", farm: "F2", cycles: [crated] },
  ],
  teams: [{ name: "HT-1", team_number: "1", unit: "B1", members: [{ employee: "E1", employee_name: "Amina" }] }],
  pickers: [{ name: "E1", employee_name: "Amina" }, { name: "E2", employee_name: "Brian" }],
  stores: [{ name: "Store - U", label: "Store" }],
  default_store: "Store - U",
  scanning: false,
};
const recorded = (over: Partial<harvest.RecordedHarvest> = {}): harvest.RecordedHarvest => ({
  batch: "HB-1", stock_entry: "SE-1", production_harvest: "PH-1", unit: "B1", cycle: "CYC-1", harvest_date: "2026-12-08",
  container: "Crate", containers: 5, weighed_qty: 0, estimated_qty: 50, uom: "Kg", warehouse: "Store - U", work: [], ...over,
});

const open = (props: Partial<React.ComponentProps<typeof RecordHarvestDialog>> = {}) =>
  render(
    <ToastProvider>
      <RecordHarvestDialog crop="Avocado" onClose={props.onClose ?? (() => {})} onSaved={props.onSaved} {...props} />
    </ToastProvider>,
  );

const saveButton = () => screen.getByRole("button", { name: "Record harvest" });

describe("RecordHarvestDialog", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.mocked(harvest.entryOptions).mockReset().mockResolvedValue(options);
    vi.mocked(harvest.recordHarvest).mockReset().mockResolvedValue(recorded());
  });

  it("enters containers for a crop harvested in containers and shows the estimate", async () => {
    const onSaved = vi.fn();
    const onClose = vi.fn();
    open({ defaultBlock: "B1", onSaved, onClose });
    const count = await screen.findByLabelText("Crates");
    expect(saveButton()).toBeDisabled();
    fireEvent.change(count, { target: { value: "5" } });
    expect(screen.getByTestId("harvest-estimate").textContent).toContain("5 crates ≈ 50 Kg received into Store - U");
    fireEvent.click(saveButton());
    await waitFor(() =>
      expect(harvest.recordHarvest).toHaveBeenCalledWith(
        expect.objectContaining({ unit: "B1", cycle: "CYC-1", containers: 5, harvestor: null, team: null, warehouse: "Store - U" }),
      ),
    );
    expect(vi.mocked(harvest.recordHarvest).mock.calls[0][0]).not.toHaveProperty("qty");
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(onClose).toHaveBeenCalled();
  });

  it("enters a weighed quantity for a crop with no container", async () => {
    vi.mocked(harvest.recordHarvest).mockResolvedValue(recorded({ unit: "B2", container: null, containers: 0, estimated_qty: 12.5 }));
    open({ defaultBlock: "B2" });
    fireEvent.change(await screen.findByLabelText("Quantity (Kg)"), { target: { value: "12.5" } });
    fireEvent.click(saveButton());
    await waitFor(() => expect(harvest.recordHarvest).toHaveBeenCalledWith(expect.objectContaining({ unit: "B2", qty: 12.5 })));
    expect(vi.mocked(harvest.recordHarvest).mock.calls[0][0]).not.toHaveProperty("containers");
  });

  it("counts whole containers only", async () => {
    open({ defaultBlock: "B1" });
    fireEvent.change(await screen.findByLabelText("Crates"), { target: { value: "2.5" } });
    expect(saveButton()).toBeDisabled();
    expect(screen.getByText("Count whole crates.")).toBeInTheDocument();
  });

  it("narrows the blocks to the farm picked", async () => {
    open();
    await screen.findByRole("combobox", { name: "Farm" });
    fireEvent.click(screen.getByRole("combobox", { name: "Block" }));
    expect(await screen.findByRole("option", { name: "F1 · Block 1" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "F2 · Block 3" })).toBeInTheDocument();
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    fireEvent.click(screen.getByRole("combobox", { name: "Farm" }));
    fireEvent.click(await screen.findByRole("option", { name: "Farm Two" }));
    fireEvent.click(screen.getByRole("combobox", { name: "Block" }));
    const list = await screen.findByRole("listbox");
    expect(within(list).queryByRole("option", { name: /Block 1/ })).toBeNull();
    expect(within(list).getByRole("option", { name: "Block 2" })).toBeInTheDocument();
    expect(within(list).getByRole("option", { name: "Block 3" })).toBeInTheDocument();
  });

  it("records per picker", async () => {
    open({ defaultBlock: "B1" });
    await screen.findByLabelText("Crates");
    fireEvent.click(screen.getByRole("button", { name: "Per picker" }));
    fireEvent.click(screen.getByRole("button", { name: "Picker 1" }));
    fireEvent.click(await screen.findByRole("option", { name: "Brian" }));
    fireEvent.change(screen.getByLabelText("Crates 1"), { target: { value: "3" } });
    fireEvent.click(saveButton());
    await waitFor(() =>
      expect(harvest.recordHarvest).toHaveBeenCalledWith(expect.objectContaining({ unit: "B1", rows: [{ harvestor: "E2", containers: 3 }] })),
    );
  });

  it("keeps the dialog open and says why when the server refuses", async () => {
    vi.mocked(harvest.recordHarvest).mockResolvedValue({ error: "That cycle is not running on this block." });
    const onClose = vi.fn();
    open({ defaultBlock: "B1", onClose });
    fireEvent.change(await screen.findByLabelText("Crates"), { target: { value: "1" } });
    fireEvent.click(saveButton());
    expect(await screen.findByText("That cycle is not running on this block.")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("says so when no block can be harvested", async () => {
    vi.mocked(harvest.entryOptions).mockResolvedValue({ ...options, farms: [], blocks: [] });
    open();
    expect(await screen.findByText(/No block of Avocado has a running cycle/)).toBeInTheDocument();
    expect(saveButton()).toBeDisabled();
  });
});
