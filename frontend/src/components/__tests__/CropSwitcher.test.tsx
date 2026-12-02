import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { CropSwitcher } from "@/components/CropSwitcher";
import type { Boot, Crop } from "@/lib/api";
import { CropProvider } from "@/lib/crops";
import type { SectionCrop } from "@/lib/properties";

const crops: SectionCrop[] = [
  { name: "Test Crop X", crop_name: "Crop X", color: "#aa3300", properties: { uses_crop_cycles: 1, has_irrigation: 1 }, sub_crops: [] },
  { name: "Test Crop Y", crop_name: "Crop Y", color: null, properties: { uses_crop_cycles: 1 }, sub_crops: [] },
];
const section = (over: Partial<Crop> = {}): Crop => ({
  name: "Test Section A", crop_key: "test-section-a", accent_color: "#336699", icon_key: "", unit_label: "Block",
  parent_unit_label: "Farm", sub_unit_label: "Row", yield_uom: "kg", layout: "fields",
  properties: { uses_crop_cycles: 1, has_irrigation: 1 }, section_crops: crops, ...over,
});

function renderSwitcher(crop: Crop) {
  const boot = { crops: [crop], farms: [], can_see_pay: false, can_plan: false, can_manage: false } as Boot;
  return render(
    <CropProvider crop={crop} boot={boot}>
      <CropSwitcher />
    </CropProvider>,
  );
}

const setHash = (h: string) =>
  act(() => {
    window.history.replaceState(null, "", h);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });

describe("CropSwitcher", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", "#/test-section-a/plan");
  });

  it("is hidden for a section with one crop or none", () => {
    const one = renderSwitcher(section({ section_crops: [crops[0]] }));
    expect(one.queryByRole("navigation")).toBeNull();
    one.unmount();
    const none = renderSwitcher(section({ section_crops: [] }));
    expect(none.queryByRole("navigation")).toBeNull();
  });

  it("shows All and each crop, All pressed by default, as a wrapping row", () => {
    renderSwitcher(section());
    const nav = screen.getByRole("navigation", { name: "Crop" });
    expect(nav.className).toContain("flex-row");
    expect(nav.className).toContain("flex-wrap");
    expect(screen.getByRole("button", { name: "All" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "Crop X" }).getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByRole("button", { name: "Crop Y" })).toBeTruthy();
  });

  it("puts the chosen crop in the hash and keeps the page when the crop has it", async () => {
    renderSwitcher(section());
    fireEvent.click(screen.getByRole("button", { name: "Crop Y" }));
    expect(window.location.hash).toBe("#/test-section-a/plan?fc=Test+Crop+Y");
    await waitFor(() => expect(screen.getByRole("button", { name: "Crop Y" }).getAttribute("aria-pressed")).toBe("true"));
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    expect(window.location.hash).toBe("#/test-section-a/plan");
  });

  it("lands on the section's first page when the chosen crop lacks the open one", () => {
    setHash("#/test-section-a/irrigation?farm=F1");
    renderSwitcher(section());
    fireEvent.click(screen.getByRole("button", { name: "Crop Y" }));
    expect(window.location.hash).toBe("#/test-section-a/overview?farm=F1&fc=Test+Crop+Y");
  });

  it("keeps the irrigation page for the crop that has it", () => {
    setHash("#/test-section-a/irrigation");
    renderSwitcher(section());
    fireEvent.click(screen.getByRole("button", { name: "Crop X" }));
    expect(window.location.hash).toBe("#/test-section-a/irrigation?fc=Test+Crop+X");
  });
});
