import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/Toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import * as api from "@/lib/crop-setup-api";
import { CropSetup } from "@/pages/CropSetup";
import { setupData } from "@/components/crop-setup/__tests__/fixtures";

vi.mock("@/lib/crop-setup-api", () => ({ getCropSetup: vi.fn(), createCrop: vi.fn() }));
vi.mock("@/components/cycles/ItemField", () => ({
  ItemField: ({ id, value, onChange }: { id?: string; value: string; onChange: (v: string) => void }) => (
    <input id={id} aria-label={id} value={value} onChange={(e) => onChange(e.target.value)} />
  ),
}));
// the wizard is the same wherever it is opened from: it never reads the current crop
vi.mock("@/lib/crops", () => ({
  useCurrentCrop: () => {
    throw new Error("CropSetup must not call useCurrentCrop");
  },
}));

function renderWizard(onOpen = vi.fn()) {
  render(
    <TooltipProvider>
      <ToastProvider>
        <CropSetup onOpen={onOpen} />
      </ToastProvider>
    </TooltipProvider>,
  );
  return onOpen;
}

const heading = () => screen.getByRole("heading", { level: 2 }).textContent;
const next = () => fireEvent.click(screen.getByRole("button", { name: /Next/ }));
const stepNames = () =>
  within(screen.getByRole("list", { name: "Crop setup steps" })).getAllByRole("button").map((b) => b.textContent?.replace(/^\d+\s*/, ""));
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const toggle = (name: string) => fireEvent.click(screen.getByRole("switch", { name }));

/** Fill the crop and group steps and land on What it does. */
async function throughCropAndGroup() {
  await screen.findByRole("heading", { level: 2, name: "The crop" });
  type("Crop name", "Test Herb");
  fireEvent.click(screen.getByRole("radio", { name: "Test Category" }));
  next();
  expect(heading()).toBe("Crop group");
  fireEvent.click(screen.getByRole("radio", { name: "Test Group A" }));
  next();
  expect(heading()).toBe("What it does");
}

describe("CropSetup", () => {
  beforeEach(() => {
    vi.mocked(api.getCropSetup).mockReset().mockResolvedValue(setupData());
    vi.mocked(api.createCrop).mockReset().mockResolvedValue({
      crop: "Test Herb", crop_name: "Test Herb", crop_group: "Test Group A", crop_key: "test-group-a", category: "Test Category",
      product: null, varieties: ["Test Basil"], units: [], cycles: [],
    });
  });

  it("walks the steps with Back and Next, each explained, Next held until the step is complete", async () => {
    renderWizard();
    await screen.findByRole("heading", { level: 2, name: "The crop" });
    expect(stepNames()).toEqual(["The crop", "Crop group", "What it does", "Harvest", "Forecast", "Varieties", "Where it grows", "Review"]);
    expect(screen.getByText(/Name the crop and say what it is/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Back/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Next/ })).toBeDisabled();
    expect(screen.getByTestId("cs-step-problem")).toHaveTextContent("Give the crop a name.");
    type("Crop name", "test crop x");
    expect(screen.getByTestId("cs-step-problem")).toHaveTextContent("already exists");
    // later steps cannot be jumped to yet
    expect(screen.getByRole("button", { name: /Review/ })).toBeDisabled();
    type("Crop name", "Test Herb");
    fireEvent.click(screen.getByRole("radio", { name: "Test Category" }));
    next();
    expect(heading()).toBe("Crop group");
    expect(screen.getByText(/A crop sits in exactly one crop group/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Back/ }));
    expect(heading()).toBe("The crop");
    expect(screen.getByLabelText("Crop name")).toHaveValue("Test Herb");
  });

  it("shows a dry matter step only when dry matter testing is ticked", async () => {
    renderWizard();
    await throughCropAndGroup();
    expect(stepNames()).not.toContain("Dry matter");
    toggle("Dry matter testing");
    expect(stepNames()).toEqual(["The crop", "Crop group", "What it does", "Harvest", "Forecast", "Dry matter", "Varieties", "Where it grows", "Review"]);
    toggle("Dry matter testing");
    expect(stepNames()).not.toContain("Dry matter");
  });

  it("explains each tick and opens only the settings of what is ticked", async () => {
    renderWizard();
    await throughCropAndGroup();
    expect(within(screen.getByTestId("cs-property-has_irrigation")).getByText(/Pivot Irrigation page/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Irrigation mm per week")).toBeNull();
    toggle("Irrigation");
    expect(screen.getByLabelText("Irrigation mm per week")).toBeInTheDocument();
    // a harvest property's settings wait for the Harvest step
    toggle("Graded at harvest");
    expect(screen.queryByTestId("table-grades")).toBeNull();
    expect(within(screen.getByTestId("cs-property-harvest_grading")).getByText(/come on the Harvest step/)).toBeInTheDocument();
    next();
    expect(heading()).toBe("Harvest");
    expect(screen.getByTestId("table-grades")).toBeInTheDocument();
    expect(screen.queryByTestId("setup-settings-harvested_in_containers")).toBeNull();
    expect(screen.getByText(/Count sizes is off/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: /In containers/ }));
    expect(screen.getByTestId("setup-settings-harvested_in_containers")).toBeInTheDocument();
    expect(screen.getByText("In Kg")).toBeInTheDocument(); // the content per container is in the harvest unit
  });

  it("asks only the figures the forecast method works from", async () => {
    renderWizard();
    await throughCropAndGroup();
    next(); // harvest
    next();
    expect(heading()).toBe("Forecast");
    // picked from the ticks, changeable
    expect(screen.getByRole("radio", { name: "Per hectare" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByLabelText("Yield per hectare (Kg)")).toBeInTheDocument();
    expect(screen.queryByLabelText("Yield per plant (Kg)")).toBeNull();
    expect(screen.getByRole("radio", { name: "Tree model" })).toBeDisabled(); // its tick is off
    fireEvent.click(screen.getByRole("radio", { name: "Per cut" }));
    expect(screen.getByLabelText("Yield per plant per cut (Kg)")).toBeInTheDocument();
    expect(screen.getByLabelText("Cuts (flushes) per planting")).toBeInTheDocument();
    expect(screen.queryByLabelText("Yield per hectare (Kg)")).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Manual" }));
    expect(screen.queryByTestId("cs-forecast-figures")).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Per hectare" }));
    expect(screen.queryByLabelText("Weeks between picks")).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Every few weeks" }));
    expect(screen.getByRole("button", { name: /Next/ })).toBeDisabled();
    type("Weeks between picks", "3");
    expect(screen.getByRole("button", { name: /Next/ })).toBeEnabled();
  });

  it("builds one payload, reviews it and creates the crop", async () => {
    const onOpen = renderWizard();
    await throughCropAndGroup();
    toggle("Uses crop cycles");
    next(); // harvest
    next(); // forecast
    type("Yield per hectare (Kg)", "8000");
    type("Losses (%)", "5");
    next();
    expect(heading()).toBe("Varieties");
    type("Variety 1 name", "Test Basil");
    fireEvent.click(screen.getByRole("button", { name: /Add a variety/ }));
    type("Variety 2 name", "Test Mint");
    fireEvent.change(screen.getAllByLabelText("Yield per hectare (Kg)")[1], { target: { value: "6000" } });
    next();
    expect(heading()).toBe("Where it grows");
    fireEvent.click(screen.getByRole("radio", { name: "Pick blocks now" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Test Plot 1" }));
    expect(screen.getByRole("checkbox", { name: "Test Plot 2" })).toBeDisabled(); // it grows another group now
    toggle("Start the first cycle on each block");
    fireEvent.click(screen.getByRole("radio", { name: "Test Mint" }));
    next();
    expect(heading()).toBe("Review");
    const review = screen.getByTestId("cs-review");
    expect(within(review).getByTestId("cs-review-crop")).toHaveTextContent("Test Herb");
    expect(within(review).getByTestId("cs-review-group")).toHaveTextContent("Test Group A (with Test Crop X)");
    expect(within(review).getByTestId("cs-review-properties")).toHaveTextContent("Uses crop cycles");
    expect(within(review).getByTestId("cs-review-forecast")).toHaveTextContent("Per hectare");
    expect(within(review).getByTestId("cs-review-varieties")).toHaveTextContent("Test Mint");
    expect(within(review).getByTestId("cs-review-where")).toHaveTextContent("Test Plot 1");
    expect(api.createCrop).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /Create Test Herb/ }));
    await waitFor(() => expect(api.createCrop).toHaveBeenCalledTimes(1));
    const payload = vi.mocked(api.createCrop).mock.calls[0][0];
    expect(payload.crop).toMatchObject({ crop_name: "Test Herb", crop_group: "Test Category", harvest_uom: "Kg" });
    expect(payload.group).toEqual({ section: "Test Group A" });
    expect(payload.properties).toMatchObject({ uses_crop_cycles: 1, has_irrigation: 0 });
    expect(payload.forecast).toMatchObject({ method: "Per hectare", expected_yield_per_ha: 8000, losses_pct: 5, harvest_pattern: "Once" });
    expect(payload.varieties).toEqual([{ variety_name: "Test Basil" }, { variety_name: "Test Mint", expected_yield_per_ha: 6000 }]);
    expect(payload.units).toEqual(["Test Plot 1"]);
    expect(payload.first_cycle).toMatchObject({ status: "Planned", variety: "Test Mint" });

    expect(await screen.findByTestId("cs-created")).toHaveTextContent("Test Herb is set up");
    fireEvent.click(screen.getByRole("button", { name: "Crop settings" }));
    expect(onOpen).toHaveBeenCalledWith("#/test-group-a/settings");
  });

  it("the review's Edit opens the step, and a server refusal is shown with nothing made", async () => {
    vi.mocked(api.createCrop).mockResolvedValue({ error: "A variety called Test Basil already exists." });
    renderWizard();
    await throughCropAndGroup();
    next();
    next();
    type("Yield per hectare (Kg)", "8000");
    next();
    type("Variety 1 name", "Test Basil");
    next();
    next();
    expect(heading()).toBe("Review");
    fireEvent.click(screen.getByRole("button", { name: "Edit Forecast" }));
    expect(heading()).toBe("Forecast");
    fireEvent.click(screen.getByRole("button", { name: /Review/ }));
    fireEvent.click(screen.getByRole("button", { name: /Create Test Herb/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A variety called Test Basil already exists.");
    expect(screen.queryByTestId("cs-created")).toBeNull();
  });

  it("makes a new crop group and a new category", async () => {
    renderWizard();
    await screen.findByRole("heading", { level: 2, name: "The crop" });
    type("Crop name", "Test Herb");
    fireEvent.click(screen.getByRole("radio", { name: "+ New category" }));
    type("New category name", "Test Herbs");
    next();
    fireEvent.click(screen.getByRole("radio", { name: "Make a new crop group" }));
    type("Crop group name", "Test Herb Group");
    expect(screen.getByTestId("cs-step-problem")).toHaveTextContent("one block");
    type("One block is called", "Bed");
    next();
    expect(heading()).toBe("What it does");
  });

  it("lets a non-manager look but not create", async () => {
    vi.mocked(api.getCropSetup).mockResolvedValue(setupData({ can_edit: false }));
    renderWizard();
    expect(await screen.findByRole("note")).toHaveTextContent("Only a production manager can add a crop");
    await throughCropAndGroup();
    next();
    next();
    fireEvent.click(screen.getByRole("radio", { name: "Manual" }));
    next();
    next();
    next();
    expect(heading()).toBe("Review");
    expect(screen.getByRole("button", { name: /Create Test Herb/ })).toBeDisabled();
  });

  it("says why it could not load", async () => {
    vi.mocked(api.getCropSetup).mockResolvedValue({ error: "You are not permitted to see Production Field Crop." });
    renderWizard();
    expect(await screen.findByRole("alert")).toHaveTextContent("not permitted");
  });
});
