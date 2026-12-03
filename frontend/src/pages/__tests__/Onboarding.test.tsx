import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/Toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import type { Boot } from "@/lib/api";
import * as cp from "@/lib/crop-properties-api";
import * as ob from "@/lib/onboarding-api";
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
  });

  it("walks the steps in order with back and next", async () => {
    renderOnboarding();
    await screen.findByRole("heading", { level: 2, name: "Sections" });
    const steps = within(screen.getByRole("list", { name: "Setup steps" })).getAllByRole("button").map((b) => b.textContent?.replace(/^\d+\s*/, ""));
    expect(steps).toEqual(["Sections", "Crops", "Properties", "Settings", "Varieties", "Labour & plug-ins"]);
    expect(screen.getByRole("button", { name: /Back/ })).toBeDisabled();
    const order: (string | null)[] = [heading()];
    for (let i = 0; i < 5; i++) {
      fireEvent.click(screen.getByRole("button", { name: /Next/ }));
      order.push(heading());
    }
    expect(order).toEqual(["Sections", "Crops", "Properties", "Settings", "Varieties", "Labour & plug-ins"]);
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
    fireEvent.change(await screen.findByLabelText("Section name"), { target: { value: "Test Section B" } });
    fireEvent.click(screen.getByRole("radio", { name: "Greenhouses or blocks with beds" }));
    fireEvent.change(screen.getByLabelText("Type of unit"), { target: { value: "House" } });
    fireEvent.change(screen.getByLabelText("Part of a unit is called (optional)"), { target: { value: "Bed" } });
    fireEvent.click(screen.getByRole("button", { name: "Save section" }));
    await waitFor(() => expect(ob.saveSection).toHaveBeenCalled());
    expect(vi.mocked(ob.saveSection).mock.calls[0][0]).toMatchObject({ crop_name: "Test Section B", layout: "beds", unit_label: "House", sub_unit_label: "Bed", parent_unit_label: null, unit_is_primary: true });
  });

  it("places a crop in a section with set_section_crops", async () => {
    renderOnboarding();
    await screen.findByRole("heading", { level: 2, name: "Sections" });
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
          { ...onboardingData().crops[0], properties: { harvested_in_crates: 1 } },
          { ...onboardingData().crops[1], properties: { grown_for_silage: 1 } },
        ],
      }),
    );
    renderOnboarding();
    await screen.findByRole("heading", { level: 2, name: "Sections" });
    fireEvent.click(screen.getByRole("button", { name: /4\s*Settings/ }));
    expect(await screen.findByRole("tab", { name: "Test Crop X" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Test Crop Y" })).toBeNull();
  });

  it("adds a variety", async () => {
    renderOnboarding();
    await screen.findByRole("heading", { level: 2, name: "Sections" });
    fireEvent.click(screen.getByRole("button", { name: /5\s*Varieties/ }));
    expect(screen.getByText(/Settings › Varieties/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Variety name"), { target: { value: "Test Variety" } });
    fireEvent.click(screen.getByRole("button", { name: /Add variety/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Choose the crop/);
    expect(saveVariety).not.toHaveBeenCalled();
  });

  it("finish calls complete_onboarding, then onDone", async () => {
    const onDone = renderOnboarding();
    await screen.findByRole("heading", { level: 2, name: "Sections" });
    fireEvent.click(screen.getByRole("button", { name: /6\s*Labour/ }));
    expect(screen.getByText("Test Plug-in")).toBeInTheDocument();
    expect(screen.getByText("Casual Labourers")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Finish/ }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(ob.completeOnboarding).toHaveBeenCalledTimes(1);
    expect(vi.mocked(ob.completeOnboarding).mock.invocationCallOrder[0]).toBeLessThan(onDone.mock.invocationCallOrder[0]);
  });

  it("does not call onDone when completing fails", async () => {
    vi.mocked(ob.completeOnboarding).mockResolvedValue({ error: "Nope" });
    const onDone = renderOnboarding();
    await screen.findByRole("heading", { level: 2, name: "Sections" });
    fireEvent.click(screen.getByRole("button", { name: /6\s*Labour/ }));
    fireEvent.click(screen.getByRole("button", { name: /Finish/ }));
    await waitFor(() => expect(ob.completeOnboarding).toHaveBeenCalled());
    expect(onDone).not.toHaveBeenCalled();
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
      expect(within(crop).getByText("Harvested in crates")).toBeInTheDocument();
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
    });

    it("Looks right completes the setup", async () => {
      const onDone = renderOnboarding();
      fireEvent.click(await screen.findByRole("button", { name: /Looks right/ }));
      await waitFor(() => expect(onDone).toHaveBeenCalled());
      expect(ob.completeOnboarding).toHaveBeenCalled();
    });
  });
});
