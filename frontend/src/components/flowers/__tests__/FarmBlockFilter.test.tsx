import "@testing-library/jest-dom/vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FarmBlockFilter } from "@/components/flowers/FarmBlockFilter";
import * as frappe from "@/lib/frappe";
import { renderPage } from "@/pages/__tests__/testkit";

vi.mock("@/lib/frappe", async (orig) => ({ ...(await orig<typeof frappe>()), call: vi.fn() }));

const OPTIONS = {
  mode: "block",
  farms: [
    { farm: "Bondet", blocks: [{ name: "Bondet - Block 1", label: "Block 1", beds: 10, cycles: 1 }] },
    { farm: "Kariki", blocks: [{ name: "Kariki - Block 9", label: "Block 9", beds: 5, cycles: 2 }, { name: "Kariki - Block 7", label: "Block 7", beds: 2, cycles: 0 }] },
  ],
};

describe("FarmBlockFilter", () => {
  beforeEach(() => {
    vi.mocked(frappe.call).mockResolvedValue(OPTIONS as never);
    window.history.replaceState(null, "", "#/avocado/cycles");
  });

  it("offers the farms, and block options follow the chosen farm", async () => {
    // a different crop name per test keeps the module cache from hiding a call
    window.history.replaceState(null, "", "#/avocado/cycles?farm=Kariki");
    renderPage(<FarmBlockFilter />);
    await waitFor(() => expect(frappe.call).toHaveBeenCalledWith("upande_production.api.flowers.farms_and_blocks", { crop: "Avocado" }));
    fireEvent.click(await screen.findByRole("button", { name: "Block" }));
    expect(await screen.findByRole("option", { name: "Block 9" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Block 7" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /Block 1$/ })).not.toBeInTheDocument();
    // searchable
    fireEvent.change(screen.getByPlaceholderText("Type to search…"), { target: { value: "9" } });
    expect(screen.queryByRole("option", { name: "Block 7" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("option", { name: "Block 9" }));
    expect(window.location.hash).toBe("#/avocado/cycles?farm=Kariki&block=Kariki+-+Block+9");
  });

  it("shows Clear when a filter is on, and clears it from the URL", async () => {
    window.history.replaceState(null, "", "#/avocado/cycles?farm=Bondet");
    renderPage(<FarmBlockFilter />);
    fireEvent.click(await screen.findByRole("button", { name: "Clear" }));
    expect(window.location.hash).toBe("#/avocado/cycles");
    expect(screen.queryByRole("button", { name: "Clear" })).not.toBeInTheDocument();
  });

  it("farmOnly has no block control", async () => {
    renderPage(<FarmBlockFilter farmOnly />);
    expect(await screen.findByRole("combobox", { name: "Farm" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Block" })).not.toBeInTheDocument();
  });
});
