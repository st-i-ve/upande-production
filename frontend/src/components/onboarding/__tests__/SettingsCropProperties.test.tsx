import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CROP, renderPage } from "@/pages/__tests__/helpers";
import type { Crop } from "@/lib/api";
import * as cp from "@/lib/crop-properties-api";
import { getOnboarding } from "@/lib/onboarding-api";
import { CATALOG, cropProps, onboardingData } from "./fixtures";

vi.mock("@/lib/api", () => ({ listOperations: vi.fn(), saveOperation: vi.fn(), listProtocols: vi.fn() }));
vi.mock("@/lib/varieties-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/varieties-api")>()),
  listVarieties: vi.fn(),
  listRules: vi.fn(),
}));
vi.mock("@/lib/protocols-api", () => ({ listProtocolFamilies: vi.fn() }));
vi.mock("@/lib/crop-model-api", () => ({ getCropModel: vi.fn(), saveCropModel: vi.fn() }));
vi.mock("@/lib/field-crops-api", async (orig) => ({ ...(await orig<typeof import("@/lib/field-crops-api")>()), getCropTree: vi.fn() }));
vi.mock("@/lib/onboarding-api", () => ({ getOnboarding: vi.fn() }));
vi.mock("@/lib/sampling-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/sampling-api")>()),
  getSamplingCatalog: vi.fn(),
  getCropSampling: vi.fn(),
  saveCropSampling: vi.fn(),
}));
vi.mock("@/lib/crop-properties-api", () => ({
  getPropertyCatalog: vi.fn(),
  getCropProperties: vi.fn(),
  saveCropProperties: vi.fn(),
  saveSubCropOverrides: vi.fn(),
  setSectionCrops: vi.fn(),
}));

import { listOperations, listProtocols } from "@/lib/api";
import { getCropTree } from "@/lib/field-crops-api";
import { listProtocolFamilies } from "@/lib/protocols-api";
import { listRules, listVarieties } from "@/lib/varieties-api";
import { getCropSampling, getSamplingCatalog, saveCropSampling } from "@/lib/sampling-api";
import { Settings } from "@/pages/Settings";

const SECTION: Crop = { ...CROP, name: "Test Section A", crop_key: "test-section-a" };

const openTab = async (name: string) => fireEvent.mouseDown(await screen.findByRole("tab", { name }), { button: 0 });

describe("Settings: crop properties and the setup wizard", () => {
  beforeEach(() => {
    vi.mocked(listOperations).mockResolvedValue({ rows: [] });
    vi.mocked(listProtocols).mockResolvedValue({ rows: [] });
    vi.mocked(listProtocolFamilies).mockResolvedValue({ families: [] });
    vi.mocked(listVarieties).mockResolvedValue({ varieties: [] });
    vi.mocked(listRules).mockResolvedValue({ rules: [] });
    vi.mocked(getCropTree).mockResolvedValue({
      groups: [{ name: "Vegetable Crops", parent: null, sort_order: 1 }],
      crops: [
        { name: "Test Crop X", crop_name: "Test Crop X", crop_group: "Vegetable Crops", product: null, harvest_uom: "Kg", color: null, enabled: 1, sub_crops: [] },
        { name: "Test Crop Y", crop_name: "Test Crop Y", crop_group: "Vegetable Crops", product: null, harvest_uom: "Kg", color: null, enabled: 1, sub_crops: [] },
      ],
    });
    vi.mocked(getOnboarding).mockReset().mockResolvedValue(onboardingData());
    vi.mocked(cp.getPropertyCatalog).mockResolvedValue({ properties: CATALOG });
    vi.mocked(cp.getCropProperties).mockReset().mockResolvedValue(cropProps());
    vi.mocked(cp.setSectionCrops).mockReset().mockImplementation(async (section, crops) => ({ section, crops }));
  });
  afterEach(() => {
    window.location.hash = "";
  });

  it("has a Crop properties tab with the section's crops (read from get_onboarding without boot section_crops)", async () => {
    renderPage(<Settings />, {}, SECTION);
    await openTab("Crop properties");
    expect(await screen.findByRole("tab", { name: "Test Crop X", selected: true })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Test Crop Y" })).toBeNull();
    expect(await screen.findByRole("switch", { name: "Harvested in containers" })).toBeInTheDocument();
    expect(cp.getCropProperties).toHaveBeenCalledWith("Test Crop X");
  });

  it("uses the bootstrap's section_crops when it carries them", async () => {
    const withCrops = { ...SECTION, section_crops: [{ name: "Test Crop Y", crop_name: "Test Crop Y", properties: {}, sub_crops: [] }] } as Crop;
    renderPage(<Settings />, {}, withCrops);
    await openTab("Crop properties");
    expect(await screen.findByRole("tab", { name: "Test Crop Y", selected: true })).toBeInTheDocument();
    await waitFor(() => expect(cp.getCropProperties).toHaveBeenCalledWith("Test Crop Y"));
    expect(getOnboarding).not.toHaveBeenCalled();
  });

  it("shows the Setup wizard button to managers, and it opens the setup route", async () => {
    renderPage(<Settings />, {}, SECTION);
    fireEvent.click(await screen.findByRole("button", { name: /Setup wizard/ }));
    expect(window.location.hash).toBe("#/test-section-a/setup");
  });

  it("hides the Setup wizard button from everyone else", async () => {
    renderPage(<Settings />, { can_manage: false }, SECTION);
    await screen.findByRole("tab", { name: "Crop properties" });
    expect(screen.queryByRole("button", { name: /Setup wizard/ })).toBeNull();
  });

  it("has a Sampling tab with the same editor as the setup wizard", async () => {
    vi.mocked(getSamplingCatalog).mockResolvedValue({
      can_edit: true,
      calculations: ["Direct value", "Wet and dry weights", "Count", "Measurement"],
      sampled_items: ["Bed", "Plant", "Fruit", "Unit"],
      records_in: ["Sampling Record", "Dry Matter Test", "Yield Sample"],
      types: [
        {
          name: "Test Bed Sampling", sampling_type_name: "Test Bed Sampling", enabled: 1, sampled_item: "Bed", measures: "Plants per bed",
          records_in: "Sampling Record", default_method: "m-count", description: null,
          methods: [{ name: "m-count", method_name: "Plant count", sampling_type: "Test Bed Sampling", enabled: 1, calculation: "Count", result_uom: "plants", instrument: null, sample_size: null, frequency_days: 14, description: null }],
        },
      ],
    });
    vi.mocked(getCropSampling).mockResolvedValue({ field_crop: "Test Crop X", crop_name: "Test Crop X", can_edit: true, rows: [], effective: [], sub_crops: [] });
    vi.mocked(saveCropSampling).mockResolvedValue({ name: "Test Crop X", rows: [] });
    renderPage(<Settings />, {}, SECTION);
    await openTab("Sampling");
    expect(await screen.findByTestId("sampling-type-Test Bed Sampling")).toHaveTextContent("every 14 days");
    expect(await screen.findByRole("tab", { name: "Test Crop X", selected: true })).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("switch", { name: "Sample Test Bed Sampling" }));
    fireEvent.click(screen.getByRole("button", { name: "Save sampling for Test Crop X" }));
    await waitFor(() =>
      expect(saveCropSampling).toHaveBeenCalledWith("Test Crop X", [{ sampling_type: "Test Bed Sampling", default_method: null, sample_size: null, frequency_days: null }], null),
    );
  });

  it("the Crops tab places crops in this crop group", async () => {
    renderPage(<Settings />, {}, SECTION);
    await openTab("Crops");
    const y = await screen.findByRole("switch", { name: "Test Crop Y in this crop group" });
    expect(y.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(y);
    await waitFor(() => expect(cp.setSectionCrops).toHaveBeenCalledWith("Test Section A", ["Test Crop X", "Test Crop Y"]));
    await waitFor(() => expect(screen.getByRole("switch", { name: "Test Crop Y in this crop group" }).getAttribute("aria-checked")).toBe("true"));
  });
});
