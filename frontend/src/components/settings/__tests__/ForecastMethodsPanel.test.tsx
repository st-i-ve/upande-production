import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/forecast-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/forecast-api")>()),
  forecastMatrix: vi.fn(),
  saveCropForecast: vi.fn(),
  saveVarietyForecast: vi.fn(),
}));
import { ToastProvider } from "@/components/Toast";
import { ForecastMethodsPanel, containerText } from "@/components/settings/ForecastMethodsPanel";
import * as api from "@/lib/forecast-api";
import type { CropForecastRow, ForecastMatrix } from "@/lib/forecast-api";

const NO_TREE = "The crop does not have the tree yield model property.";
const NO_CUT = "No variety has a flush table or stems per cut with a number of flushes.";

function crop(over: Partial<CropForecastRow> = {}): CropForecastRow {
  return {
    name: "Test Veg",
    crop_name: "Test Veg",
    section: "Test Section",
    method: null,
    default_method: "Per hectare",
    effective_method: "Per hectare",
    methods: [
      { method: "Tree model", missing: NO_TREE },
      { method: "Per hectare", missing: null },
      { method: "Per plant", missing: null },
      { method: "Per cut", missing: NO_CUT },
      { method: "Manual", missing: null },
    ],
    unit: "Kg",
    container: "Crate",
    weighed: false,
    content_per_container: 20,
    losses_pct: 5,
    samples_correct: 0,
    varieties: [
      {
        name: "Test Var",
        variety_name: "Test Var",
        method: null,
        methods: [
          { method: "Tree model", missing: NO_TREE },
          { method: "Per hectare", missing: null },
          { method: "Per plant", missing: "No variety has an expected yield per plant." },
          { method: "Per cut", missing: NO_CUT },
          { method: "Manual", missing: null },
        ],
      },
    ],
    ...over,
  };
}

const matrix = (over: Partial<ForecastMatrix> = {}): ForecastMatrix => ({
  sections: [
    { name: "Test Section", crops: [crop()] },
    { name: "Test Beds", crops: [crop({ name: "Test Stem", crop_name: "Test Stem", unit: "Stems", container: "Bucket", content_per_container: 100, effective_method: "Per cut", method: "Per cut", varieties: [], methods: crop().methods.map((m) => (m.method === "Per cut" ? { ...m, missing: null } : m)) })] },
  ],
  methods: ["Tree model", "Per hectare", "Per plant", "Per cut", "Manual"],
  can_edit: true,
  ...over,
});

const wrap = () => render(<ToastProvider><ForecastMethodsPanel /></ToastProvider>);

describe("ForecastMethodsPanel", () => {
  beforeEach(() => {
    vi.mocked(api.forecastMatrix).mockReset().mockResolvedValue(matrix());
    vi.mocked(api.saveCropForecast).mockReset().mockResolvedValue(crop());
    vi.mocked(api.saveVarietyForecast).mockReset().mockResolvedValue({ name: "Test Var", method: "Per hectare" });
  });

  it("groups crops by section with one method picked per row", async () => {
    wrap();
    expect(await screen.findByText("Test Section")).toBeInTheDocument();
    expect(screen.getByText("Test Beds")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Test Veg: Per hectare" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Test Stem: Per cut" })).toBeChecked();
    expect(screen.getByText("(from its data)")).toBeInTheDocument(); // Test Veg's method is the default
    expect(screen.getByText("20 Kg per crate")).toBeInTheDocument();
    expect(screen.getByText("100 Stems per bucket")).toBeInTheDocument();
  });

  it("disables a method missing its inputs and says what is missing", async () => {
    wrap();
    const tree = await screen.findByRole("radio", { name: "Test Veg: Tree model" });
    expect(tree).toBeDisabled();
    expect(tree.parentElement).toHaveAttribute("title", NO_TREE);
    expect(screen.getByRole("radio", { name: "Test Veg: Per plant" })).toBeEnabled();
  });

  it("saves a crop's method, losses and samples", async () => {
    wrap();
    fireEvent.click(await screen.findByRole("radio", { name: "Test Veg: Per plant" }));
    await waitFor(() => expect(api.saveCropForecast).toHaveBeenCalledWith("Test Veg", { method: "Per plant" }));
    const losses = screen.getByRole("textbox", { name: "Test Veg: losses %" });
    fireEvent.change(losses, { target: { value: "12" } });
    fireEvent.blur(losses);
    await waitFor(() => expect(api.saveCropForecast).toHaveBeenCalledWith("Test Veg", { losses_pct: 12 }));
    fireEvent.click(screen.getByRole("switch", { name: "Test Veg: samples correct it" }));
    await waitFor(() => expect(api.saveCropForecast).toHaveBeenCalledWith("Test Veg", { samples_correct: 1 }));
  });

  it("expands to the varieties for an override", async () => {
    wrap();
    expect(screen.queryByTestId("forecast-variety-Test Var")).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Show the varieties of Test Veg" }));
    expect(screen.getByRole("radio", { name: "Test Var: as the crop" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Test Var: Per plant" })).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: "Test Var: Per hectare" }));
    await waitFor(() => expect(api.saveVarietyForecast).toHaveBeenCalledWith("Test Var", "Per hectare"));
  });

  it("is read-only for a user who cannot edit", async () => {
    vi.mocked(api.forecastMatrix).mockResolvedValue(matrix({ can_edit: false }));
    wrap();
    expect(await screen.findByRole("radio", { name: "Test Veg: Per plant" })).toBeDisabled();
    expect(screen.getByRole("switch", { name: "Test Veg: samples correct it" })).toBeDisabled();
    expect(screen.getByText(/Only a Production Manager/)).toBeInTheDocument();
  });

  it("describes the container", () => {
    expect(containerText({ container: null, weighed: true, content_per_container: null, unit: "Kg" })).toBe("Weighed");
    expect(containerText({ container: "Bunch", weighed: false, content_per_container: null, unit: "Bunch" })).toBe("bunch");
    expect(containerText({ container: null, weighed: false, content_per_container: null, unit: null })).toBe("—");
  });
});
