import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderPage } from "./helpers";

vi.mock("@/lib/api", () => ({ listOperations: vi.fn(), saveOperation: vi.fn(), listProtocols: vi.fn() }));
vi.mock("@/lib/protocols-api", () => ({
  listProtocolFamilies: vi.fn(),
  newVersion: vi.fn(),
  submitForApproval: vi.fn(),
  approveProtocol: vi.fn(),
  sendBackProtocol: vi.fn(),
  saveProtocolDraft: vi.fn(),
}));
import { listOperations } from "@/lib/api";
import { listProtocolFamilies, type ProtocolFamily, type ProtocolVersion } from "@/lib/protocols-api";
import { FlowerProtocols } from "@/pages/flowers/FlowerProtocols";

const FLOWERS = {
  name: "Summer Flowers", crop_key: "summer-flowers", accent_color: "#36b", icon_key: "eryngium", unit_label: "Block",
  parent_unit_label: "Farm", sub_unit_label: "Bed", yield_uom: "Nos", desk_launcher: "Crop Production desk",
};

const ver = (): ProtocolVersion => ({
  name: "Eryngium Sirius", protocol_name: "Eryngium Sirius", crop: "Summer Flowers", item: "24365", version: 1,
  version_status: "Active", review_note: null,
  key_activities: [
    { operation: "OP-1", week: 1, repeats: "Every cycle", planned_qty: null, description: null },
    { operation: "OP-2", week: 7, repeats: "Every cycle", planned_qty: null, description: "First pinch" },
  ],
  cultural_activities: [],
  capital_activities: [],
} as unknown as ProtocolVersion);

describe("flower crop Protocols page", () => {
  beforeEach(() => {
    vi.mocked(listOperations).mockResolvedValue({
      rows: [
        { name: "OP-1", operation_name: "Planting", activity_type: "Planting", category: "Other" },
        { name: "OP-2", operation_name: "Pinching", activity_type: "Key activity", category: "Pruning" },
      ],
    });
    const v = ver();
    const fam: ProtocolFamily = { family: "Eryngium Sirius", label: "Eryngium Sirius", crop: "Summer Flowers", item: "24365", active: v.name, has_pending: false, versions: [v] };
    vi.mocked(listProtocolFamilies).mockResolvedValue({ families: [fam] });
  });

  it("lists the crop's Production Protocols with the Mutara protocol list, key activities first", async () => {
    renderPage(<FlowerProtocols />, {}, FLOWERS);
    expect(await screen.findByRole("heading", { name: "Protocols", level: 1 })).toBeInTheDocument();
    expect(listProtocolFamilies).toHaveBeenCalledWith("Summer Flowers");
    fireEvent.click(await screen.findByRole("button", { name: /Eryngium Sirius/ }));
    expect(await screen.findByText("Key activities")).toBeInTheDocument();
    expect(screen.getByText("Pinching")).toBeInTheDocument();
    expect(screen.getByText("First pinch")).toBeInTheDocument();
    // nothing of crop material planning
    for (const t of ["Growing Cycle", "Grades & Losses", "Plant and Materials Planning"]) expect(screen.queryByText(t)).toBeNull();
  });

  it("has the Activities tab for the crop's operations", async () => {
    renderPage(<FlowerProtocols />, {}, FLOWERS);
    fireEvent.mouseDown(await screen.findByRole("tab", { name: "Activities" }), { button: 0 });
    expect(await screen.findByDisplayValue("Pinching")).toBeInTheDocument();
  });
});
