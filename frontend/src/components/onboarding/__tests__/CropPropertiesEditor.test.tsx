import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/Toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import { CropPropertiesEditor, coerce, selectOptions } from "@/components/onboarding/CropPropertiesEditor";
import * as cp from "@/lib/crop-properties-api";
import { cropProps } from "./fixtures";

vi.mock("@/lib/crop-properties-api", async (orig) => ({
  ...(await orig<typeof cp>()),
  getCropProperties: vi.fn(),
  saveCropProperties: vi.fn(),
  saveSubCropOverrides: vi.fn(),
}));

const wrap = (ui: React.ReactElement) =>
  render(
    <TooltipProvider>
      <ToastProvider>{ui}</ToastProvider>
    </TooltipProvider>,
  );

describe("helpers", () => {
  it("reads select options with Frappe's blank line", () => {
    expect(selectOptions("\nSeason\nPlanting")).toEqual({ values: ["Season", "Planting"], clearable: true });
    expect(selectOptions("Samples\nTagged fruit")).toEqual({ values: ["Samples", "Tagged fruit"], clearable: false });
  });
  it("coerces numbers and checks", () => {
    expect(coerce("Float", "2.5")).toBe(2.5);
    expect(coerce("Int", "")).toBeNull();
    expect(coerce("Check", true)).toBe(1);
    expect(coerce("Data", "60")).toBe("60");
  });
});

describe("CropPropertiesEditor", () => {
  beforeEach(() => {
    vi.mocked(cp.getCropProperties).mockReset().mockResolvedValue(cropProps());
    vi.mocked(cp.saveCropProperties).mockReset().mockResolvedValue({ name: "Test Crop X" });
    vi.mocked(cp.saveSubCropOverrides).mockReset().mockResolvedValue({ name: "Test Sub" });
  });

  it("ticking a property reveals only its own settings", async () => {
    wrap(<CropPropertiesEditor fieldCrop="Test Crop X" />);
    const crates = await screen.findByRole("switch", { name: "Harvested in containers" });
    expect(screen.queryByLabelText("Content per container")).toBeNull();
    expect(screen.queryByTestId("table-cut_stages")).toBeNull();
    fireEvent.click(crates);
    expect(await screen.findByLabelText("Content per container")).toBeInTheDocument();
    // the other properties' settings stay hidden
    expect(screen.queryByTestId("table-cut_stages")).toBeNull();
    fireEvent.click(screen.getByRole("switch", { name: "Has cut stages" }));
    expect(await screen.findByTestId("table-cut_stages")).toBeInTheDocument();
  });

  it("saves the ticks, the ticked settings and the table rows", async () => {
    wrap(<CropPropertiesEditor fieldCrop="Test Crop X" />);
    fireEvent.click(await screen.findByRole("switch", { name: "Harvested in containers" }));
    fireEvent.change(await screen.findByLabelText("Content per container"), { target: { value: "12.5" } });
    fireEvent.click(screen.getByRole("switch", { name: "Has cut stages" }));
    fireEvent.click(await screen.findByRole("button", { name: "Add a row to Cut stages" }));
    fireEvent.change(screen.getByLabelText("Cut stages row 1 Value"), { target: { value: "Stage A" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Test Crop X" }));
    await waitFor(() => expect(cp.saveCropProperties).toHaveBeenCalled());
    const [crop, data] = vi.mocked(cp.saveCropProperties).mock.calls[0];
    expect(crop).toBe("Test Crop X");
    expect(data.properties).toMatchObject({ harvested_in_containers: 1, has_cut_stages: 1, grown_for_silage: 1, uses_crop_cycles: 0 });
    expect(data.values).toEqual({ harvest_container: "Crate", content_per_container: 12.5 });
    expect(data.tables).toEqual({ cut_stages: [{ value: "Stage A" }] });
  });

  it("offers the containers and a weighed choice, with the content in the harvest unit", async () => {
    wrap(<CropPropertiesEditor fieldCrop="Test Crop X" />);
    fireEvent.click(await screen.findByRole("switch", { name: "Harvested in containers" }));
    const picker = await screen.findByRole("combobox", { name: "Harvest container" });
    expect(picker).toHaveTextContent("Crate");
    expect(screen.getByText("In Kg")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Content per container"), { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Test Crop X" }));
    await waitFor(() => expect(cp.saveCropProperties).toHaveBeenCalled());
    expect(vi.mocked(cp.saveCropProperties).mock.calls[0][1].values).toEqual({ harvest_container: "Crate", content_per_container: 20 });
  });

  it("properties mode shows the ticks but no settings", async () => {
    wrap(<CropPropertiesEditor fieldCrop="Test Crop X" mode="properties" />);
    fireEvent.click(await screen.findByRole("switch", { name: "Harvested in containers" }));
    expect(screen.queryByLabelText("Content per container")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Save Test Crop X" }));
    await waitFor(() => expect(cp.saveCropProperties).toHaveBeenCalled());
    expect(vi.mocked(cp.saveCropProperties).mock.calls[0][1]).toEqual({ properties: { uses_crop_cycles: 0, has_cut_stages: 0, harvested_in_containers: 1, grown_for_silage: 1 } });
  });

  it("settings mode lists only the ticked properties that have settings", async () => {
    const data = cropProps();
    data.properties[2].value = 1; // crates on
    vi.mocked(cp.getCropProperties).mockResolvedValue(data);
    wrap(<CropPropertiesEditor fieldCrop="Test Crop X" mode="settings" />);
    expect(await screen.findByLabelText("Content per container")).toBeInTheDocument();
    expect(screen.queryByRole("switch", { name: "Harvested in containers" })).toBeNull();
    expect(screen.queryByTestId("property-grown_for_silage")).toBeNull(); // ticked, but nothing to fill in
    expect(screen.queryByTestId("property-has_cut_stages")).toBeNull(); // not ticked
  });

  it("saves a sub-crop override", async () => {
    vi.mocked(cp.getCropProperties).mockResolvedValue(cropProps({ sub_crops: [{ name: "Test Sub", sub_crop_name: "Test Sub", overrides: {} }] }));
    wrap(<CropPropertiesEditor fieldCrop="Test Crop X" />);
    const group = await screen.findByRole("radiogroup", { name: "Test Sub: Has cut stages" });
    fireEvent.click(group.querySelector('[role="radio"]:nth-child(2)')!);
    fireEvent.click(screen.getByRole("button", { name: "Save Test Crop X" }));
    await waitFor(() => expect(cp.saveSubCropOverrides).toHaveBeenCalled());
    expect(vi.mocked(cp.saveSubCropOverrides).mock.calls[0]).toEqual(["Test Sub", { has_cut_stages: "Yes" }]);
  });

  it("is read-only when the user cannot edit", async () => {
    vi.mocked(cp.getCropProperties).mockResolvedValue(cropProps({ can_edit: false }));
    wrap(<CropPropertiesEditor fieldCrop="Test Crop X" />);
    expect(await screen.findByRole("switch", { name: "Harvested in containers" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: /^Save/ })).toBeNull();
    expect(screen.getByText(/read these properties but not change/)).toBeInTheDocument();
  });

  it("uses the catalog's labels", async () => {
    wrap(<CropPropertiesEditor fieldCrop="Test Crop X" catalog={[{ key: "grown_for_silage", label: "Silage crop", settings: [] }]} />);
    expect(await screen.findByRole("switch", { name: "Silage crop" })).toBeInTheDocument();
  });
});
