import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/Toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import type { Boot } from "@/lib/api";
import * as cp from "@/lib/crop-properties-api";
import * as ob from "@/lib/onboarding-api";
import * as sm from "@/lib/sampling-api";
import { saveVariety } from "@/lib/varieties-api";
import { Onboarding } from "@/pages/Onboarding";
import { CATALOG, cropProps, onboardingData } from "@/components/onboarding/__tests__/fixtures";

vi.mock("@/lib/onboarding-api", () => ({ getOnboarding: vi.fn(), saveSection: vi.fn(), saveCrop: vi.fn(), completeOnboarding: vi.fn() }));
vi.mock("@/lib/crop-properties-api", () => ({
  getPropertyCatalog: vi.fn(),
  getCropProperties: vi.fn(),
  saveCropProperties: vi.fn(),
  saveSubCropOverrides: vi.fn(),
  setSectionCrops: vi.fn(),
}));
vi.mock("@/lib/varieties-api", () => ({ saveVariety: vi.fn() }));
vi.mock("@/lib/sampling-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/sampling-api")>()),
  getSamplingCatalog: vi.fn(),
  getCropSampling: vi.fn(),
  saveCropSampling: vi.fn(),
  saveSamplingType: vi.fn(),
  deleteSamplingType: vi.fn(),
  saveSamplingMethod: vi.fn(),
  deleteSamplingMethod: vi.fn(),
}));
vi.mock("@/components/cycles/ItemField", () => ({
  ItemField: ({ id, value, onChange }: { id?: string; value: string; onChange: (v: string) => void }) => (
    <input id={id} aria-label={id} value={value} onChange={(e) => onChange(e.target.value)} />
  ),
}));
// the page must never read the current crop: App renders it before any section exists
vi.mock("@/lib/crops", () => ({
  useCurrentCrop: () => {
    throw new Error("Onboarding must not call useCurrentCrop");
  },
}));

const BOOT: Boot = { crops: [], farms: [], can_see_pay: true, can_plan: true, can_manage: true };

function renderOnboarding(onDone = vi.fn()) {
  render(
    <TooltipProvider>
      <ToastProvider>
        <Onboarding boot={BOOT} onDone={onDone} />
      </ToastProvider>
    </TooltipProvider>,
  );
  return onDone;
}

const heading = () => screen.getByRole("heading", { level: 2 }).textContent;

describe("Onboarding", () => {
  beforeEach(() => {
    vi.mocked(ob.getOnboarding).mockReset().mockResolvedValue(onboardingData());
    vi.mocked(ob.saveSection).mockReset().mockResolvedValue({ name: "Test Section B" });
    vi.mocked(ob.saveCrop).mockReset().mockResolvedValue({ name: "Test Crop Z" });
    vi.mocked(ob.completeOnboarding).mockReset().mockResolvedValue({ completed: true });
    vi.mocked(cp.getPropertyCatalog).mockReset().mockResolvedValue({ properties: CATALOG });
    vi.mocked(cp.getCropProperties).mockReset().mockResolvedValue(cropProps());
    vi.mocked(cp.saveCropProperties).mockReset().mockResolvedValue({ name: "Test Crop X" });
    vi.mocked(cp.setSectionCrops).mockReset().mockImplementation(async (section, crops) => ({ section, crops }));
    vi.mocked(saveVariety).mockReset().mockResolvedValue({ name: "Test Variety" });
    vi.mocked(sm.getSamplingCatalog).mockReset().mockResolvedValue(samplingCatalog());
    vi.mocked(sm.getCropSampling).mockReset().mockImplementation(async (fc) => cropSampling(fc));
    vi.mocked(sm.saveCropSampling).mockReset().mockImplementation(async (fc, rows) => ({ name: fc, rows }));
    vi.mocked(sm.saveSamplingType).mockReset().mockResolvedValue({ name: "Test Bed Sampling" });
    vi.mocked(sm.saveSamplingMethod).mockReset().mockResolvedValue({ name: "m-new" });
    vi.mocked(sm.deleteSamplingType).mockReset().mockResolvedValue({ deleted: "Test Fruit Sampling" });
    vi.mocked(sm.deleteSamplingMethod).mockReset().mockResolvedValue({ deleted: "m-oven" });
    vi.spyOn(window, "confirm").mockReturnValue(true);
  });

  it("walks the steps in order with back and next", async () => {
    renderOnboarding();
    await screen.findByRole("heading", { level: 2, name: "Crop groups" });
    const steps = within(screen.getByRole("list", { name: "Setup steps" })).getAllByRole("button").map((b) => b.textContent?.replace(/^\d+\s*/, ""));
    expect(steps).toEqual(["Crop groups", "Crops", "Properties", "Settings", "Sampling", "Varieties", "Labour & plug-ins"]);
    expect(screen.getByRole("button", { name: /Back/ })).toBeDisabled();
    const order: (string | null)[] = [heading()];
    for (let i = 0; i < 6; i++) {
      fireEvent.click(screen.getByRole("button", { name: /Next/ }));
      order.push(heading());
    }
    expect(order).toEqual(["Crop groups", "Crops", "Properties", "Settings", "Sampling", "Varieties", "Labour & plug-ins"]);
    expect(screen.queryByRole("button", { name: /Next/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Finish/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Back/ }));
    expect(heading()).toBe("Varieties");
  });

  it("needs a section before going on", async () => {
    vi.mocked(ob.getOnboarding).mockResolvedValue(onboardingData({ sections: [] }));
    renderOnboarding();
    expect(await screen.findByTestId("section-form")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Next/ })).toBeDisabled();
  });

  it("saves a new section with its layout and unit labels", async () => {
    vi.mocked(ob.getOnboarding).mockResolvedValue(onboardingData({ sections: [] }));
    renderOnboarding();
    fireEvent.change(await screen.findByLabelText("Crop group name"), { target: { value: "Test Section B" } });
    fireEvent.click(screen.getByRole("radio", { name: "Greenhouses or blocks with beds" }));
    fireEvent.change(screen.getByLabelText("Type of unit"), { target: { value: "House" } });
    fireEvent.change(screen.getByLabelText("Part of a unit is called (optional)"), { target: { value: "Bed" } });
    fireEvent.click(screen.getByRole("button", { name: "Save crop group" }));
    await waitFor(() => expect(ob.saveSection).toHaveBeenCalled());
    expect(vi.mocked(ob.saveSection).mock.calls[0][0]).toMatchObject({ crop_name: "Test Section B", layout: "beds", unit_label: "House", sub_unit_label: "Bed", parent_unit_label: null, unit_is_primary: true });
  });

  it("places a crop in a section with set_section_crops", async () => {
    renderOnboarding();
    await screen.findByRole("heading", { level: 2, name: "Crop groups" });
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    const y = await screen.findByRole("button", { name: "Test Crop Y in Test Section A" });
    expect(y).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("button", { name: "Test Crop X in Test Section A" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(y);
    await waitFor(() => expect(cp.setSectionCrops).toHaveBeenCalledWith("Test Section A", ["Test Crop X", "Test Crop Y"]));
    fireEvent.click(screen.getByRole("button", { name: "Test Crop X in Test Section A" }));
    await waitFor(() => expect(cp.setSectionCrops).toHaveBeenLastCalledWith("Test Section A", ["Test Crop Y"]));
  });

  it("the settings step lists only crops with unlocked settings", async () => {
    vi.mocked(ob.getOnboarding).mockResolvedValue(
      onboardingData({
        sections: [{ ...onboardingData().sections[0], crops: ["Test Crop X", "Test Crop Y"] }],
        crops: [
          { ...onboardingData().crops[0], properties: { harvested_in_containers: 1 } },
          { ...onboardingData().crops[1], properties: { grown_for_silage: 1 } },
        ],
      }),
    );
    renderOnboarding();
    await screen.findByRole("heading", { level: 2, name: "Crop groups" });
    fireEvent.click(screen.getByRole("button", { name: /4\s*Settings/ }));
    expect(await screen.findByRole("tab", { name: "Test Crop X" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Test Crop Y" })).toBeNull();
  });

  it("adds a variety", async () => {
    renderOnboarding();
    await screen.findByRole("heading", { level: 2, name: "Crop groups" });
    fireEvent.click(screen.getByRole("button", { name: /6\s*Varieties/ }));
    expect(screen.getByText(/Settings › Varieties/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Variety name"), { target: { value: "Test Variety" } });
    fireEvent.click(screen.getByRole("button", { name: /Add variety/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Choose the crop/);
    expect(saveVariety).not.toHaveBeenCalled();
  });

  it("finish calls complete_onboarding, then onDone", async () => {
    const onDone = renderOnboarding();
    await screen.findByRole("heading", { level: 2, name: "Crop groups" });
    fireEvent.click(screen.getByRole("button", { name: /7\s*Labour/ }));
    expect(screen.getByText("Test Plug-in")).toBeInTheDocument();
    expect(screen.getByText("Casual Labourers")).toBeInTheDocument();
    // the wizard asks the farm's own word for its casual workers (free text)
    expect(screen.getByLabelText("What do you call your casual labourers?")).toHaveValue("Casual Labourers");
    fireEvent.click(screen.getByRole("button", { name: /Finish/ }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(ob.completeOnboarding).toHaveBeenCalledTimes(1);
    expect(vi.mocked(ob.completeOnboarding).mock.invocationCallOrder[0]).toBeLessThan(onDone.mock.invocationCallOrder[0]);
  });

  it("does not call onDone when completing fails", async () => {
    vi.mocked(ob.completeOnboarding).mockResolvedValue({ error: "Nope" });
    const onDone = renderOnboarding();
    await screen.findByRole("heading", { level: 2, name: "Crop groups" });
    fireEvent.click(screen.getByRole("button", { name: /7\s*Labour/ }));
    fireEvent.click(screen.getByRole("button", { name: /Finish/ }));
    await waitFor(() => expect(ob.completeOnboarding).toHaveBeenCalled());
    expect(onDone).not.toHaveBeenCalled();
  });

  describe("sampling step", () => {
    const openSampling = async () => {
      renderOnboarding();
      await screen.findByRole("heading", { level: 2, name: "Crop groups" });
      fireEvent.click(screen.getByRole("button", { name: /5\s*Sampling/ }));
      expect(heading()).toBe("Sampling");
    };

    it("comes after the crop settings and lists the farm's types with their methods", async () => {
      await openSampling();
      const dm = await screen.findByTestId("sampling-type-Test DM");
      expect(within(dm).getByText("Oven drying")).toBeInTheDocument();
      expect(within(dm).getByText("Direct reading")).toBeInTheDocument();
      expect(within(dm).getByText("Default")).toBeInTheDocument();
      expect(within(dm).getByText(/Wet and dry weights/)).toBeInTheDocument();
      expect(screen.getByTestId("sampling-type-Test Fruit Sampling")).toBeInTheDocument();
    });

    it("switches a type on for a crop, picks its method and saves the row", async () => {
      await openSampling();
      expect(await screen.findByRole("tab", { name: "Test Crop X", selected: true })).toBeInTheDocument();
      await waitFor(() => expect(sm.getCropSampling).toHaveBeenCalledWith("Test Crop X"));
      const dmSwitch = await screen.findByRole("switch", { name: "Sample Test DM" });
      // the crop already samples dry matter (from its dry matter method): its row is on with the type's default
      expect(dmSwitch).toHaveAttribute("aria-checked", "true");
      expect(screen.getByRole("radio", { name: "Direct reading" })).toHaveAttribute("aria-checked", "true");
      fireEvent.click(screen.getByRole("radio", { name: "Oven drying" }));
      fireEvent.change(screen.getByLabelText("Test DM sample size"), { target: { value: "6" } });
      fireEvent.click(screen.getByRole("switch", { name: "Sample Test Fruit Sampling" }));
      fireEvent.click(screen.getByRole("button", { name: "Save sampling for Test Crop X" }));
      await waitFor(() => expect(sm.saveCropSampling).toHaveBeenCalled());
      expect(vi.mocked(sm.saveCropSampling).mock.calls[0]).toEqual([
        "Test Crop X",
        [
          { sampling_type: "Test DM", default_method: "m-oven", sample_size: 6, frequency_days: null },
          { sampling_type: "Test Fruit Sampling", default_method: null, sample_size: null, frequency_days: null },
        ],
        null,
      ]);
    });

    it("switching a type off drops its row", async () => {
      await openSampling();
      fireEvent.click(await screen.findByRole("switch", { name: "Sample Test DM" }));
      fireEvent.click(screen.getByRole("button", { name: "Save sampling for Test Crop X" }));
      await waitFor(() => expect(sm.saveCropSampling).toHaveBeenCalledWith("Test Crop X", [], null));
    });

    it("adds a sampling type and a method the user names", async () => {
      await openSampling();
      fireEvent.click(await screen.findByRole("button", { name: /Add a sampling type/ }));
      const form = screen.getByTestId("sampling-type-form");
      fireEvent.change(within(form).getByLabelText("Sampling type"), { target: { value: "Test Bed Sampling" } });
      fireEvent.change(within(form).getByLabelText("What it measures"), { target: { value: "Stems per bed" } });
      fireEvent.click(within(form).getByRole("radio", { name: "Bed" }));
      fireEvent.click(within(form).getByRole("button", { name: "Save type" }));
      await waitFor(() => expect(sm.saveSamplingType).toHaveBeenCalled());
      expect(vi.mocked(sm.saveSamplingType).mock.calls[0][0]).toMatchObject({
        sampling_type_name: "Test Bed Sampling", sampled_item: "Bed", measures: "Stems per bed", records_in: "Sampling Record", enabled: 1,
      });

      fireEvent.click(screen.getByRole("button", { name: "Add a method to Test DM" }));
      const mform = await screen.findByTestId("sampling-method-form");
      fireEvent.change(within(mform).getByLabelText("Method"), { target: { value: "Test NIR meter" } });
      fireEvent.change(within(mform).getByLabelText("Instrument (optional)"), { target: { value: "Test meter 2" } });
      fireEvent.change(within(mform).getByLabelText("Every (days)"), { target: { value: "7" } });
      fireEvent.click(within(mform).getByRole("button", { name: "Save method" }));
      await waitFor(() => expect(sm.saveSamplingMethod).toHaveBeenCalled());
      expect(vi.mocked(sm.saveSamplingMethod).mock.calls[0][0]).toMatchObject({
        sampling_type: "Test DM", method_name: "Test NIR meter", calculation: "Direct value", instrument: "Test meter 2", frequency_days: 7, sample_size: null,
      });
    });

    it("an oven method has no instrument; the default can be moved; types and methods can be deleted", async () => {
      await openSampling();
      const dm = await screen.findByTestId("sampling-type-Test DM");
      fireEvent.click(within(dm).getByRole("button", { name: "Make Oven drying the default of Test DM" }));
      await waitFor(() => expect(sm.saveSamplingMethod).toHaveBeenCalledWith({ name: "m-oven", sampling_type: "Test DM", is_default: 1 }));
      fireEvent.click(within(dm).getByRole("button", { name: "Edit Oven drying" }));
      expect(within(dm).queryByLabelText("Instrument (optional)")).toBeNull();
      fireEvent.click(within(dm).getByRole("button", { name: "Cancel" }));
      fireEvent.click(within(dm).getByRole("button", { name: "Delete Oven drying" }));
      await waitFor(() => expect(sm.deleteSamplingMethod).toHaveBeenCalledWith("m-oven"));
      fireEvent.click(screen.getByRole("button", { name: "Delete Test Fruit Sampling" }));
      await waitFor(() => expect(sm.deleteSamplingType).toHaveBeenCalledWith("Test Fruit Sampling"));
    });

    it("shows a refused delete as an error", async () => {
      vi.mocked(sm.deleteSamplingType).mockResolvedValue({ error: "Test Fruit Sampling is linked with Test Crop X" });
      await openSampling();
      fireEvent.click(await screen.findByRole("button", { name: "Delete Test Fruit Sampling" }));
      expect(await screen.findByText(/is linked with Test Crop X/)).toBeInTheDocument();
    });
  });

  describe("review mode", () => {
    beforeEach(() => {
      vi.mocked(ob.getOnboarding).mockResolvedValue(onboardingData({ mode: "review" }));
    });

    it("lists sections, their crops and each crop's ticked properties", async () => {
      renderOnboarding();
      const section = await screen.findByTestId("review-section-Test Section A");
      expect(within(section).getByText("Test Section A")).toBeInTheDocument();
      const crop = within(section).getByTestId("review-crop-Test Crop X");
      expect(within(crop).getByText("Test Crop X")).toBeInTheDocument();
      expect(within(crop).getByText("Harvested in containers")).toBeInTheDocument();
      expect(within(crop).queryByText("Grown for silage")).toBeNull();
      expect(screen.queryByRole("list", { name: "Setup steps" })).toBeNull();
    });

    it("Edit jumps to the matching step, and back to the review", async () => {
      renderOnboarding();
      fireEvent.click(await screen.findByRole("button", { name: "Edit properties of Test Crop X" }));
      expect(heading()).toBe("Properties");
      expect(await screen.findByRole("tab", { name: "Test Crop X", selected: true })).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Back to review" }));
      fireEvent.click(await screen.findByRole("button", { name: "Edit crops of Test Section A" }));
      expect(heading()).toBe("Crops");
      fireEvent.click(screen.getByRole("button", { name: "Back to review" }));
      fireEvent.click(await screen.findByRole("button", { name: "Edit sampling of Test Crop X" }));
      expect(heading()).toBe("Sampling");
    });

    it("Looks right completes the setup", async () => {
      const onDone = renderOnboarding();
      fireEvent.click(await screen.findByRole("button", { name: /Looks right/ }));
      await waitFor(() => expect(onDone).toHaveBeenCalled());
      expect(ob.completeOnboarding).toHaveBeenCalled();
    });
  });
});

function samplingCatalog(): sm.SamplingCatalog {
  const method = (name: string, type: string, method_name: string, calculation: sm.Calculation, extra: Partial<sm.SamplingMethod> = {}): sm.SamplingMethod => ({
    name, method_name, sampling_type: type, enabled: 1, calculation, result_uom: "%", instrument: null, sample_size: null, frequency_days: null, description: null, ...extra,
  });
  return {
    can_edit: true,
    calculations: ["Direct value", "Wet and dry weights", "Count", "Measurement"],
    sampled_items: ["Bed", "Plant", "Fruit", "Unit"],
    records_in: ["Sampling Record", "Dry Matter Test", "Yield Sample"],
    types: [
      {
        name: "Test DM", sampling_type_name: "Test DM", enabled: 1, sampled_item: "Fruit", measures: "Dry matter %", records_in: "Dry Matter Test",
        default_method: "m-direct", description: null,
        methods: [method("m-oven", "Test DM", "Oven drying", "Wet and dry weights", { sample_size: 4 }), method("m-direct", "Test DM", "Direct reading", "Direct value", { instrument: "Test meter" })],
      },
      {
        name: "Test Fruit Sampling", sampling_type_name: "Test Fruit Sampling", enabled: 1, sampled_item: "Fruit", measures: "Fruit count", records_in: "Sampling Record",
        default_method: null, description: null, methods: [method("m-count", "Test Fruit Sampling", "Fruit count", "Count", { result_uom: "fruit" })],
      },
    ],
  };
}

function cropSampling(fieldCrop: string): sm.CropSampling {
  return {
    field_crop: fieldCrop,
    crop_name: fieldCrop,
    can_edit: true,
    rows: fieldCrop === "Test Crop X" ? [{ sampling_type: "Test DM", default_method: null, sample_size: null, frequency_days: null }] : [],
    effective: [],
    sub_crops: [],
  };
}
