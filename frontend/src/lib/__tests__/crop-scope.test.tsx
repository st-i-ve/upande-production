import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import type { Boot, Crop } from "@/lib/api";
import { CropProvider } from "@/lib/crops";
import { parseScope, SCOPE_KEY, useCropScope, validScope, withScope } from "@/lib/crop-scope";
import { carriedQuery } from "@/lib/router";
import type { SectionCrop } from "@/lib/properties";

const crops: SectionCrop[] = [
  { name: "Test Crop X", crop_name: "Crop X", color: "#aa3300", properties: { has_irrigation: 1 }, sub_crops: [] },
  { name: "Test Crop Y", crop_name: "Crop Y", color: null, properties: {}, sub_crops: [] },
];
const section: Crop = {
  name: "Test Section A", crop_key: "test-section-a", accent_color: "#336699", icon_key: "", unit_label: "Block",
  parent_unit_label: "Farm", sub_unit_label: "Row", yield_uom: "kg", layout: "fields", properties: { has_irrigation: 1 },
  section_crops: crops,
};
const boot = { crops: [section], farms: [], can_see_pay: false, can_plan: false, can_manage: false } as Boot;

const wrapper = ({ children }: { children: React.ReactNode }) => (
  <CropProvider crop={section} boot={boot}>{children}</CropProvider>
);

describe("crop scope in the hash", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", "#/test-section-a/plan");
  });

  it("parses and writes fc, keeping the route and other keys", () => {
    expect(SCOPE_KEY).toBe("fc");
    expect(parseScope("#/s/plan?fc=Test%20Crop%20X&farm=F")).toBe("Test Crop X");
    expect(parseScope("#/s/plan")).toBeNull();
    expect(parseScope("")).toBeNull();
    expect(withScope("#/s/plan?farm=F", "Test Crop X")).toBe("#/s/plan?farm=F&fc=Test+Crop+X");
    expect(withScope("#/s/plan?farm=F&fc=X", null)).toBe("#/s/plan?farm=F");
    expect(validScope("#/s/plan?fc=Nope", crops)).toBeNull();
    expect(validScope("#/s/plan?fc=Test+Crop+Y", crops)).toBe("Test Crop Y");
  });

  it("is carried to another page of the section and dropped on a section switch", () => {
    const hash = "#/test-section-a/plan?fc=Test+Crop+X";
    expect(carriedQuery("test-section-a", undefined, hash)).toBe("fc=Test+Crop+X");
    expect(carriedQuery("test-section-b", undefined, hash)).toBe("");
  });

  it("reads All by default, sets a crop with a new history entry, and ignores names not in the section", async () => {
    const { result } = renderHook(() => useCropScope(), { wrapper });
    expect(result.current.fieldCrop).toBeNull();
    expect(result.current.crops.map((c) => c.name)).toEqual(["Test Crop X", "Test Crop Y"]);
    const before = window.history.length;
    act(() => result.current.setFieldCrop("Test Crop X"));
    expect(window.location.hash).toBe("#/test-section-a/plan?fc=Test+Crop+X");
    expect(window.history.length).toBe(before + 1);
    // the browser announces a hash change a moment later
    await waitFor(() => expect(result.current.fieldCrop).toBe("Test Crop X"));
    expect(result.current.current?.crop_name).toBe("Crop X");
    act(() => result.current.setFieldCrop(null));
    expect(window.location.hash).toBe("#/test-section-a/plan");
    await waitFor(() => expect(result.current.fieldCrop).toBeNull());
    act(() => {
      window.history.replaceState(null, "", "#/test-section-a/plan?fc=Not+Here");
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    expect(result.current.fieldCrop).toBeNull();
    expect(result.current.current).toBeNull();
  });
});
