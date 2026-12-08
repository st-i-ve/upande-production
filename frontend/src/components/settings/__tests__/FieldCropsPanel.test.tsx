import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FieldCropsPanel, fieldCropProblem } from "@/components/settings/FieldCropsPanel";
import * as fc from "@/lib/field-crops-api";
import { renderPage } from "@/pages/__tests__/testkit";
import { setSectionCrops } from "@/lib/crop-properties-api";

vi.mock("@/lib/crop-properties-api", () => ({ setSectionCrops: vi.fn() }));

vi.mock("@/lib/field-crops-api", async (orig) => ({
  ...(await orig<typeof fc>()),
  getCropTree: vi.fn(),
  saveFieldCrop: vi.fn(),
  saveCropGroup: vi.fn(),
  saveSubCrop: vi.fn(),
}));

const tree = {
  groups: [
    { name: "Floriculture", parent: null, sort_order: 1 },
    { name: "Summer Flowers", parent: "Floriculture", sort_order: 1 },
    { name: "Vegetable Crops", parent: null, sort_order: 2 },
  ],
  crops: [
    { name: "Rose", crop_name: "Rose", crop_group: "Floriculture", product: null, harvest_uom: "Stem", color: null, enabled: 1, sub_crops: [{ name: "Spray rose", harvest_uom: "Stem" }] },
    { name: "Gypsophila", crop_name: "Gypsophila", crop_group: "Summer Flowers", product: null, harvest_uom: "Bunch", color: null, enabled: 1, sub_crops: [] },
    { name: "Cabbage", crop_name: "Cabbage", crop_group: "Vegetable Crops", product: "Cabbage", product_name: "Cabbage", harvest_uom: "Pieces", color: null, enabled: 1, sub_crops: [] },
    { name: "Potato", crop_name: "Potato", crop_group: "Vegetable Crops", product: "Potatoes", product_name: "Potatoes", harvest_uom: "Kg", color: null, enabled: 1, sub_crops: [] },
  ],
} as { groups: fc.CropGroup[]; crops: fc.FieldCrop[] };

describe("fieldCropProblem", () => {
  it("needs a name and a unit", () => {
    expect(fieldCropProblem({ crop_name: " ", harvest_uom: "Kg" })).toMatch(/name/);
    expect(fieldCropProblem({ crop_name: "Maize", harvest_uom: "" })).toMatch(/unit/);
    expect(fieldCropProblem({ crop_name: "Maize", harvest_uom: "Kg" })).toBeNull();
  });
});

describe("FieldCropsPanel", () => {
  beforeEach(() => {
    vi.mocked(fc.getCropTree).mockReset().mockResolvedValue(tree);
    vi.mocked(fc.saveFieldCrop).mockReset().mockResolvedValue({ name: "Maize" });
    vi.mocked(fc.saveCropGroup).mockReset().mockResolvedValue({ name: "Fodder Crops" });
    vi.mocked(fc.saveSubCrop).mockReset().mockResolvedValue({ name: "Standard rose" });
  });

  it("shows the group tree with Summer Flowers under Floriculture", async () => {
    renderPage(<FieldCropsPanel canEdit />);
    const floriculture = await screen.findByRole("button", { name: "Floriculture" });
    const summer = screen.getByRole("button", { name: "Summer Flowers" });
    expect(summer.closest("li")?.parentElement?.closest("li")?.contains(floriculture)).toBe(true);
    expect(screen.getByText("Rose")).toBeTruthy();
    expect(screen.getByText("Spray rose")).toBeTruthy();
  });

  it("lists the crops of the selected group with unit and product", async () => {
    renderPage(<FieldCropsPanel canEdit />);
    fireEvent.click(await screen.findByRole("button", { name: "Vegetable Crops" }));
    expect(await screen.findByText("Potato")).toBeTruthy();
    expect(screen.getByText("Pieces")).toBeTruthy();
    expect(screen.queryByText("Rose")).toBeNull();
    expect(screen.getByRole("button", { name: "Edit Cabbage" })).toBeTruthy();
  });

  it("adds a crop in the selected group with its unit", async () => {
    renderPage(<FieldCropsPanel canEdit />);
    fireEvent.click(await screen.findByRole("button", { name: "Vegetable Crops" }));
    fireEvent.click(await screen.findByRole("button", { name: /New crop/ }));
    fireEvent.change(await screen.findByLabelText("Crop name"), { target: { value: "Maize" } });
    fireEvent.click(screen.getByRole("button", { name: "Save crop" }));
    await waitFor(() => expect(fc.saveFieldCrop).toHaveBeenCalled());
    expect(vi.mocked(fc.saveFieldCrop).mock.calls[0][0]).toMatchObject({ crop_name: "Maize", crop_group: "Vegetable Crops", harvest_uom: "Kg" });
  });

  it("editing a crop does not null the fields it did not change", async () => {
    vi.mocked(fc.getCropTree).mockResolvedValue({
      ...tree,
      crops: tree.crops.map((c) => (c.name === "Cabbage" ? { ...c, scientific_name: "Brassica oleracea" } : c)),
    });
    renderPage(<FieldCropsPanel canEdit />);
    fireEvent.click(await screen.findByRole("button", { name: "Vegetable Crops" }));
    fireEvent.click(await screen.findByRole("button", { name: "Edit Cabbage" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save crop" }));
    await waitFor(() => expect(fc.saveFieldCrop).toHaveBeenCalled());
    const sent = vi.mocked(fc.saveFieldCrop).mock.calls[0][0];
    expect(sent).toMatchObject({ name: "Cabbage", harvest_uom: "Pieces" });
    expect(sent).not.toHaveProperty("scientific_name");
    expect(sent).not.toHaveProperty("product");
  });

  it("adds a sub-crop to a crop", async () => {
    renderPage(<FieldCropsPanel canEdit />);
    fireEvent.click(await screen.findByRole("button", { name: "Add sub-crop to Rose" }));
    fireEvent.change(await screen.findByLabelText("Sub-crop name"), { target: { value: "Standard rose" } });
    fireEvent.click(screen.getByRole("button", { name: "Save sub-crop" }));
    await waitFor(() => expect(fc.saveSubCrop).toHaveBeenCalled());
    expect(vi.mocked(fc.saveSubCrop).mock.calls[0][0]).toMatchObject({ sub_crop_name: "Standard rose", field_crop: "Rose" });
  });

  it("adds a group", async () => {
    renderPage(<FieldCropsPanel canEdit />);
    fireEvent.click(await screen.findByRole("button", { name: /New category/ }));
    fireEvent.change(await screen.findByLabelText("Category name"), { target: { value: "Fodder Crops" } });
    fireEvent.click(screen.getByRole("button", { name: "Save category" }));
    await waitFor(() => expect(fc.saveCropGroup).toHaveBeenCalled());
    expect(vi.mocked(fc.saveCropGroup).mock.calls[0][0]).toMatchObject({ group_name: "Fodder Crops" });
  });

  it("is read-only without edit rights", async () => {
    renderPage(<FieldCropsPanel canEdit={false} />);
    await screen.findByRole("button", { name: "Floriculture" });
    expect(screen.queryByRole("button", { name: /New crop/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /New category/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Edit Rose/ })).toBeNull();
  });

  describe("In this crop group", () => {
    beforeEach(() => {
      vi.mocked(setSectionCrops).mockReset().mockImplementation(async (section, crops) => ({ section, crops }));
    });

    it("places a crop in the section and takes one out, with set_section_crops", async () => {
      const changed = vi.fn();
      renderPage(<FieldCropsPanel canEdit section="Test Section A" sectionCrops={["Cabbage"]} onSectionCropsChange={changed} />);
      fireEvent.click(await screen.findByRole("button", { name: "Vegetable Crops" }));
      const cabbage = await screen.findByRole("switch", { name: "Cabbage in this crop group" });
      const potato = screen.getByRole("switch", { name: "Potato in this crop group" });
      expect(cabbage.getAttribute("aria-checked")).toBe("true");
      expect(potato.getAttribute("aria-checked")).toBe("false");
      fireEvent.click(potato);
      await waitFor(() => expect(setSectionCrops).toHaveBeenCalledWith("Test Section A", ["Cabbage", "Potato"]));
      await waitFor(() => expect(changed).toHaveBeenCalledWith(["Cabbage", "Potato"]));
      fireEvent.click(cabbage);
      await waitFor(() => expect(setSectionCrops).toHaveBeenLastCalledWith("Test Section A", []));
    });

    it("is for managers only, and hidden while the section's crops are unknown", async () => {
      const { unmount } = renderPage(<FieldCropsPanel canEdit={false} section="Test Section A" sectionCrops={["Rose"]} />);
      await screen.findByText("Rose");
      expect(screen.queryByRole("switch", { name: /in this crop group/ })).toBeNull();
      unmount();
      renderPage(<FieldCropsPanel canEdit section="Test Section A" sectionCrops={null} />);
      await screen.findByText("Rose");
      expect(screen.queryByRole("switch", { name: /in this crop group/ })).toBeNull();
    });
  });
});
