import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderPage } from "./helpers";
import { labourMode } from "./wm-fixtures";

vi.mock("@/lib/labourpay-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/labourpay-api")>()),
  labourModeStatus: vi.fn(),
  wmBridgeStatus: vi.fn(),
  connectWorkManagement: vi.fn(),
  disconnectWorkManagement: vi.fn(),
  getLabourSettings: vi.fn(),
  saveLabourSettings: vi.fn(),
}));
import * as pay from "@/lib/labourpay-api";
import { LabourPayPanel } from "@/components/settings/LabourPayPanel";

const settings: pay.LabourSettings = {
  labour_mode: "Built-in",
  duplicate_rule: "Block", multiple_jobs_per_day: "Warn", attendance_required: 0, attendance_source: "Production",
  max_backdate_days: 7,
  options: {
    duplicate_rule: ["Block", "Warn", "Off"],
    multiple_jobs_per_day: ["Allow", "Warn", "Block"], attendance_source: ["Production", "HRMS Attendance", "Both"],
  },
};

const gaps = {
  farms_mapped: [{ farm: "Kaitet", project: "PROJ-1" }],
  farms_unmapped: ["Mutara"],
  units_without_warehouse: [{ unit: "U1", unit_name: "Block 1", farm: "Mutara" }],
  operations_without_task: [],
};

beforeEach(() => {
  vi.mocked(pay.wmBridgeStatus).mockResolvedValue(labourMode("absent"));
  vi.mocked(pay.getLabourSettings).mockResolvedValue(settings);
  vi.mocked(pay.saveLabourSettings).mockReset();
  vi.mocked(pay.connectWorkManagement).mockReset();
  vi.mocked(pay.disconnectWorkManagement).mockReset();
});

describe("LabourPayPanel", () => {
  it("says Work Management is not installed and shows nothing else about it", async () => {
    renderPage(<LabourPayPanel canEdit />);
    expect(await screen.findByText(/Built-in — Work Management is not installed/)).toBeInTheDocument();
    expect(screen.queryByTestId("wm-banner")).toBeNull();
    expect(screen.queryByTestId("wm-gaps")).toBeNull();
    expect(screen.queryByRole("button", { name: "Connect" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Disconnect" })).toBeNull();
  });

  it("lets a manager change what the farm calls its casual workers", async () => {
    vi.mocked(pay.getLabourSettings).mockResolvedValue({ ...settings, labour_term: "Value Adders", term: { plural: "Value Adders", singular: "Value Adder" } });
    vi.mocked(pay.saveLabourSettings).mockResolvedValue({ ...settings, term: { plural: "Pickers", singular: "Picker" } });
    renderPage(<LabourPayPanel canEdit />);
    const input = await screen.findByLabelText("What do you call your casual labourers?");
    expect(input).toHaveValue("Value Adders");
    fireEvent.change(input, { target: { value: "Pickers" } });
    fireEvent.click(screen.getByRole("button", { name: "Save the word" }));
    await waitFor(() => expect(pay.saveLabourSettings).toHaveBeenCalledWith({ labour_term: "Pickers", labour_term_singular: "" }));
  });

  it("has no labour mode dropdown", async () => {
    renderPage(<LabourPayPanel canEdit />);
    await screen.findByLabelText("Backdating limit (days)");
    expect(screen.queryByText("Labour mode")).toBeNull();
  });

  it("installed but not connected: advises, lists the gaps, and a manager connects", async () => {
    vi.mocked(pay.wmBridgeStatus).mockResolvedValue({ ...labourMode("advice"), ...gaps });
    vi.mocked(pay.connectWorkManagement).mockResolvedValue({ ...labourMode("connected"), ...gaps });
    renderPage(<LabourPayPanel canEdit />);
    expect(await screen.findByText(/Built-in — production records labour itself/)).toBeInTheDocument();
    expect(screen.getByText(/connect it so labour runs there/)).toBeInTheDocument();
    const list = screen.getByTestId("wm-gaps");
    expect(list).toHaveTextContent("Farms without a Work Management project (1): Mutara");
    expect(list).toHaveTextContent("Units without a warehouse (1): Block 1");
    fireEvent.click(screen.getByRole("button", { name: "Connect" }));
    expect(await screen.findByText(/Work Management — connected on/)).toBeInTheDocument();
    expect(pay.connectWorkManagement).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Disconnect" })).toBeInTheDocument();
  });

  it("offers no Connect to someone who is not a manager", async () => {
    vi.mocked(pay.wmBridgeStatus).mockResolvedValue({ ...labourMode("advice", { can_manage: false }), ...gaps });
    renderPage(<LabourPayPanel canEdit={false} />);
    expect(await screen.findByText(/connect it so labour runs there/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect" })).toBeNull();
  });

  it("connected: states who connected it and disconnects after a confirm", async () => {
    vi.mocked(pay.wmBridgeStatus).mockResolvedValue({ ...labourMode("connected"), ...gaps });
    vi.mocked(pay.disconnectWorkManagement).mockResolvedValue(labourMode("advice"));
    renderPage(<LabourPayPanel canEdit />);
    expect(await screen.findByText(/connected on .* by manager@example.com/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Disconnect" }));
    const dialog = await screen.findByRole("dialog");
    expect(pay.disconnectWorkManagement).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Disconnect" }));
    await waitFor(() => expect(pay.disconnectWorkManagement).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Built-in — production records labour itself/)).toBeInTheDocument();
  });

  it("connected: no Disconnect for someone who is not a manager", async () => {
    vi.mocked(pay.wmBridgeStatus).mockResolvedValue({ ...labourMode("connected", { can_manage: false }), ...gaps });
    renderPage(<LabourPayPanel canEdit={false} />);
    expect(await screen.findByText(/Work Management — connected/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Disconnect" })).toBeNull();
  });

  it("saves changed values without the labour mode", async () => {
    vi.mocked(pay.saveLabourSettings).mockResolvedValue({ ...settings, max_backdate_days: 3 });
    renderPage(<LabourPayPanel canEdit />);
    const days = (await screen.findByLabelText("Backdating limit (days)")) as HTMLInputElement;
    const save = screen.getByRole("button", { name: "Save labour settings" });
    expect(screen.queryByLabelText("Daily wage")).toBeNull();
    expect(screen.queryByLabelText("Pay period")).toBeNull();
    expect(save).toBeDisabled();
    fireEvent.change(days, { target: { value: "3" } });
    fireEvent.click(save);
    await waitFor(() => expect(pay.saveLabourSettings).toHaveBeenCalled());
    const sent = vi.mocked(pay.saveLabourSettings).mock.calls[0][0];
    expect(sent).toMatchObject({ max_backdate_days: 3, attendance_required: 0 });
    expect(sent).not.toHaveProperty("labour_mode");
  });

  it("is read-only for people who cannot manage", async () => {
    renderPage(<LabourPayPanel canEdit={false} />);
    expect(await screen.findByLabelText("Backdating limit (days)")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save labour settings" })).not.toBeInTheDocument();
  });
});
