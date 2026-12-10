import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/Toast";
import { CycleStageDialog } from "@/components/cycles/CycleStageDialog";
import * as api from "@/lib/api";
import type { Cycle, CycleOutlook, KeyEvent } from "@/lib/api";
import * as setup from "@/lib/cycle-setup-api";
import * as varieties from "@/lib/varieties-api";

vi.mock("@/lib/api", async (orig) => ({ ...(await orig<typeof api>()), cycleOutlook: vi.fn() }));
vi.mock("@/lib/cycle-setup-api", async (orig) => ({ ...(await orig<typeof setup>()), cutBack: vi.fn() }));
vi.mock("@/lib/varieties-api", async (orig) => ({ ...(await orig<typeof varieties>()), getCycleStages: vi.fn() }));

const cycle = { name: "CYC-7", unit: "Block 4", variety: "Eryngium Orion", status: "Active", cycle_no: 1, protocol: "ERY-P v2", start_date: "2026-10-05" } as Cycle;

const ev = (week: number, name: string, date: string, extra: Partial<KeyEvent> = {}): KeyEvent => ({
  cycle: "CYC-7", unit: "Block 4", cycle_no: 1, week, operation: name, operation_name: name, date, kind: "key", status: "actual",
  row: `r${week}`, task_status: null, projected: false, from_cycle: null, ...extra,
});

const outlook: CycleOutlook = {
  cycle: "CYC-7", status: "Active", week_now: 10, pattern: "Interval",
  events: [ev(2, "Pinching", "2026-10-12", { task_status: "Done" }), ev(16, "Cut back", "2027-01-18", { kind: "cutback" })],
  next_events: [ev(2, "Pinching", "2027-01-25", { cycle: null, cycle_no: 2, projected: true, status: "proposed", from_cycle: "CYC-7" })],
  next_event: ev(16, "Cut back", "2027-01-18", { kind: "cutback" }),
  cutback: ev(16, "Cut back", "2027-01-18", { kind: "cutback" }),
  next_cycle: { date: "2027-01-18", source: "cutback", name: null, status: null },
  auto_advance: true, can_cut_back: true,
};

const open = (props: Partial<Parameters<typeof CycleStageDialog>[0]> = {}) =>
  render(
    <ToastProvider>
      <CycleStageDialog cycle={cycle} accent="#3f7d3a" canRecord onClose={() => {}} onChanged={() => {}} onRecordDates={() => {}} onEdit={() => {}}
        onDelete={() => {}} onClear={() => {}} {...props} />
    </ToastProvider>,
  );

describe("CycleStageDialog", () => {
  beforeEach(() => {
    vi.mocked(api.cycleOutlook).mockReset().mockResolvedValue(outlook);
    vi.mocked(varieties.getCycleStages).mockReset().mockResolvedValue({ stages: [], current_stage: null } as never);
    vi.mocked(setup.cutBack).mockReset();
  });

  it("without stages shows where the cycle is, what is next and when the next cycle starts", async () => {
    open();
    expect(await screen.findByTestId("outlook-now")).toHaveTextContent("Week 10");
    await waitFor(() => expect(screen.getByTestId("outlook-next")).toHaveTextContent("Cut back, week 16"));
    expect(screen.getByTestId("outlook-next-cycle")).toHaveTextContent("at the cutback (week 16)");
    const list = screen.getByTestId("cycle-key-events");
    expect(within(list).getByText("Cutback")).toBeInTheDocument();
    expect(within(list).getByText("Done")).toBeInTheDocument();
    expect(within(screen.getByTestId("cycle-next-events")).getByText("Pinching")).toBeInTheDocument();
    expect(screen.queryByTestId("cycle-stages")).toBeNull();
    expect(screen.queryByText("No stages.")).toBeNull();
  });

  it("lays the actions out in wrapping groups, the primary action last and destructive ones quiet", async () => {
    open();
    const bar = await screen.findByTestId("cycle-dialog-actions");
    expect(bar.className).toContain("flex-col-reverse");
    expect(bar.className).toContain("sm:flex-wrap");
    for (const group of bar.children) expect(group.className).toContain("flex-wrap");
    const [quiet, main] = Array.from(bar.children);
    expect(within(quiet as HTMLElement).getByRole("button", { name: "Clear block" })).toBeInTheDocument();
    expect(within(quiet as HTMLElement).getByRole("button", { name: "Delete" })).toBeInTheDocument();
    const buttons = within(main as HTMLElement).getAllByRole("button");
    expect(buttons[buttons.length - 1]).toHaveTextContent("Record dates");
  });

  it("lets a manager cut back now", async () => {
    vi.mocked(setup.cutBack).mockResolvedValue({ cycle: "CYC-7", next: "CYC-8", created: true, activated: false, due_for_uprooting: false, on_date: "2026-12-01" });
    const onChanged = vi.fn();
    open({ canCutBack: true, onChanged });
    fireEvent.click(await screen.findByRole("button", { name: "Cut back now" }));
    expect(screen.getByTestId("cut-back-panel")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cut back" }));
    await waitFor(() => expect(setup.cutBack).toHaveBeenCalledWith("CYC-7", expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/)));
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
  });

  it("offers no cut back to others", async () => {
    open();
    await screen.findByTestId("cycle-key-events");
    expect(screen.queryByRole("button", { name: "Cut back now" })).toBeNull();
  });

  it("offers no cut back for a continuous variety, and says why there is no next cycle", async () => {
    vi.mocked(api.cycleOutlook).mockResolvedValue({ ...outlook, pattern: "Continuous", next_cycle: null, next_events: [], auto_advance: false, can_cut_back: false });
    open({ canCutBack: true });
    await waitFor(() => expect(screen.getByTestId("outlook-next-cycle")).toHaveTextContent("harvested continuously"));
    expect(screen.queryByRole("button", { name: "Cut back now" })).toBeNull();
  });
});
