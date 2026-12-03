import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderPage } from "./helpers";

vi.mock("@/lib/labourpay-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/labourpay-api")>()),
  labourModeStatus: vi.fn(),
  getLabourSettings: vi.fn(),
  saveLabourSettings: vi.fn(),
}));
import * as pay from "@/lib/labourpay-api";
import { LabourPayPanel } from "@/components/settings/LabourPayPanel";

const settings: pay.LabourSettings = {
  labour_mode: "Automatic",
  duplicate_rule: "Block", multiple_jobs_per_day: "Warn", attendance_required: 0, attendance_source: "Production",
  max_backdate_days: 7,
  options: {
    labour_mode: ["Automatic", "Built-in only"], duplicate_rule: ["Block", "Warn", "Off"],
    multiple_jobs_per_day: ["Allow", "Warn", "Block"], attendance_source: ["Production", "HRMS Attendance", "Both"],
  },
};

beforeEach(() => {
  vi.mocked(pay.labourModeStatus).mockResolvedValue({ mode: "Automatic", wm_installed: false, wm_active: false });
  vi.mocked(pay.getLabourSettings).mockResolvedValue(settings);
  vi.mocked(pay.saveLabourSettings).mockReset();
});

describe("LabourPayPanel", () => {
  it("says Work Management is not installed", async () => {
    renderPage(<LabourPayPanel canEdit />);
    expect(await screen.findByText(/not installed — production records labour on its own/)).toBeInTheDocument();
  });

  it.each([
    [{ mode: "Automatic", wm_installed: true, wm_active: true }, /installed — labour runs through it/],
    [{ mode: "Built-in only", wm_installed: true, wm_active: false }, /installed but switched off \(Built-in only\)/],
  ] as const)("describes %j", async (status, text) => {
    vi.mocked(pay.labourModeStatus).mockResolvedValue({ ...status });
    renderPage(<LabourPayPanel canEdit />);
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it("saves changed values", async () => {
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
    expect(vi.mocked(pay.saveLabourSettings).mock.calls[0][0]).toMatchObject({ max_backdate_days: 3, attendance_required: 0 });
  });

  it("is read-only for people who cannot manage", async () => {
    renderPage(<LabourPayPanel canEdit={false} />);
    expect(await screen.findByLabelText("Backdating limit (days)")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save labour settings" })).not.toBeInTheDocument();
  });
});
