import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderPage } from "./helpers";

vi.mock("@/lib/approvals-api", () => ({
  listApprovals: vi.fn(),
  approve: vi.fn(),
  checkWork: vi.fn(),
  sendBack: vi.fn(),
  resubmit: vi.fn(),
  approvalCounts: vi.fn(),
}));
vi.mock("@/lib/protocols-api", () => ({
  pendingProtocols: vi.fn(),
  approveProtocol: vi.fn(),
  sendBackProtocol: vi.fn(),
}));
vi.mock("@/lib/labourpay-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/labourpay-api")>()),
  labourModeStatus: vi.fn(),
}));
import * as pay from "@/lib/labourpay-api";
import { labourMode } from "./wm-fixtures";
import { approveProtocol, pendingProtocols, sendBackProtocol, type PendingProtocol } from "@/lib/protocols-api";
import { approve, checkWork, listApprovals, resubmit, sendBack, type ApprovalGroup } from "@/lib/approvals-api";
import { Approvals } from "@/pages/Approvals";

const entry = (n: string, who: string) => ({
  name: n, employee: who, employee_name: who, qty: 10, uom: "Kg",
  work_date: "2026-10-26", approval_status: "Pending" as const, review_note: null,
});
const group = (key: string, over: Partial<ApprovalGroup> = {}): ApprovalGroup => ({
  key, status: "Pending", crop: "Test Crop", unit: "B1", unit_name: "Block 1", operation: "Pruning",
  operation_name: "Pruning", plan: "P1", plan_year: 2026, plan_week: 44, plan_task: "T1",
  task_planned_qty: 100, task_done_qty: 20, task_pending_qty: 10, task_status: "Open", note: null,
  unplanned: 0, uom: "Kg", work_date: "2026-10-26", submitted_by: "moses@x.com", submitted_by_name: "Moses",
  created: "2026-10-26 10:00:00", age_days: 1, stale: false, total_qty: 10, review_note: null,
  reviewed_by: null, reviewed_at: null, names: [`${key}-1`], entries: [entry(`${key}-1`, "Alice")], ...over,
});
const counts = { Pending: 2, Approved: 4, "Sent Back": 1, stale: 1 };
let lists: Record<string, ApprovalGroup[]> = {};
const fresh = () => ({
  Pending: [group("a"), group("b", { stale: true, age_days: 4, unit_name: "Block 2" })],
  "Sent Back": [group("s", { status: "Sent Back", review_note: "Recount please" })],
  Approved: [group("z", { status: "Approved" })],
});
const drop = (names: string[]) => {
  lists.Pending = lists.Pending.filter((g) => !g.names.some((n) => names.includes(n)));
};

const pv: PendingProtocol = {
  name: "Season v2", protocol_name: "Season v2", crop: "Test Crop", item: null, version: 2,
  version_status: "Pending Approval", protocol_family: "Season", previous_version: "Season",
  submitted_by: "sup@x.com", submitted_at: "2026-10-27 09:00:00", approved_by: null, approved_at: null,
  review_note: null, key_activities: [], cultural_activities: [], submitted_by_name: "Sam Supervisor",
  diff: {
    name: "Season v2", previous: "Season", fields: [],
    steps: [{
      table: "key_activities", change: "changed", operation: "OP-1", operation_name: "Fertilise",
      changes: [{ field: "planned_qty", before: 10, after: 12 }],
    }],
  },
};

beforeEach(() => {
  vi.mocked(pay.labourModeStatus).mockReset().mockResolvedValue(labourMode("absent"));
  vi.mocked(pendingProtocols).mockReset().mockResolvedValue({ rows: [pv] });
  vi.mocked(approveProtocol).mockReset().mockResolvedValue({ name: "Season v2" });
  vi.mocked(sendBackProtocol).mockReset().mockResolvedValue({ name: "Season v2" });
  lists = fresh();
  vi.mocked(listApprovals).mockReset().mockImplementation(async (_c, f) => ({
    groups: lists[f?.status ?? "Pending"], counts, stale_days: 2,
  }));
  vi.mocked(approve).mockReset().mockImplementation(async (n) => (drop(n), { approved: n }));
  vi.mocked(sendBack).mockReset().mockImplementation(async (n) => (drop(n), { sent_back: n }));
  vi.mocked(resubmit).mockReset().mockResolvedValue({ resubmitted: [] });
});

describe("Approvals", () => {
  it("All teams toggle asks the server for every team", async () => {
    renderPage(<Approvals />, { is_manager: true });
    await screen.findByTestId("approval-card-a");
    expect(vi.mocked(listApprovals).mock.calls.at(-1)?.[1]).not.toHaveProperty("allTeams");
    fireEvent.click(screen.getByRole("button", { name: "All teams" }));
    await waitFor(() => expect(vi.mocked(listApprovals).mock.calls.at(-1)?.[1]).toMatchObject({ allTeams: true }));
  });

  it("filters by farm: asks the server and narrows the block list to that farm", async () => {
    lists.Pending = [group("a", { farm: "North" }), group("b", { unit: "B2", unit_name: "Block 2", farm: "South" })];
    renderPage(<Approvals />, { is_manager: true });
    await screen.findByTestId("approval-card-a");
    fireEvent.click(screen.getByRole("combobox", { name: "Farm" }));
    fireEvent.click(await screen.findByRole("option", { name: "South" }));
    await waitFor(() => expect(vi.mocked(listApprovals).mock.calls.at(-1)?.[1]).toMatchObject({ farm: "South" }));
    fireEvent.click(screen.getByRole("combobox", { name: "Block" }));
    expect(await screen.findByRole("option", { name: "Block 2" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "Block 1" })).toBeNull();
  });

  it("no All teams toggle for someone who is not a manager", async () => {
    renderPage(<Approvals />);
    await screen.findByTestId("approval-card-a");
    expect(screen.queryByRole("button", { name: "All teams" })).toBeNull();
  });

  it("another team's work asks to confirm, then resends with the confirm", async () => {
    vi.mocked(approve).mockReset()
      .mockResolvedValueOnce({ error: "This belongs to Mary's team. Confirm to approve it anyway.", needs_confirm: true } as never)
      .mockImplementation(async (n) => (drop(n), { approved: n }));
    renderPage(<Approvals />, { is_manager: true });
    const card = await screen.findByTestId("approval-card-a");
    fireEvent.click(within(card).getByRole("button", { name: "Approve" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("This belongs to another manager's team. Act on it anyway?");
    expect(screen.getByTestId("approval-card-a")).toBeInTheDocument(); // came back after the refusal
    fireEvent.click(within(dialog).getByRole("button", { name: "Act anyway" }));
    await waitFor(() => expect(approve).toHaveBeenLastCalledWith(["a-1"], 0, 1));
    await waitFor(() => expect(screen.queryByTestId("approval-card-a")).toBeNull());
  });

  it("formats entries, total and step line with one precision", async () => {
    const e = (n: string) => ({ ...entry(n, "Alice"), qty: 2.1 });
    lists.Pending = [
      group("p", { total_qty: 6.3, task_planned_qty: 100, task_done_qty: 20, entries: [e("p-1"), e("p-2"), e("p-3")], names: ["p-1", "p-2", "p-3"] }),
    ];
    renderPage(<Approvals />);
    const card = within(await screen.findByTestId("approval-card-p"));
    expect(card.getAllByText("2.1").length).toBe(3);
    // total row (6.3) reads like the step line (6.3), not "6"
    expect(card.getAllByText("6.3").length).toBeGreaterThan(0);
    expect(screen.getByTestId("step-line").textContent).toMatch(/This submission 6\.3/);
  });

  it("shows tabs with counts and the pending cards", async () => {
    renderPage(<Approvals />);
    expect(await screen.findByTestId("approval-card-a")).toBeInTheDocument();
    expect(screen.getByTestId("count-pending")).toHaveTextContent("2");
    expect(screen.getByTestId("count-stale")).toHaveTextContent("1");
    expect(screen.getByTestId("count-sent")).toHaveTextContent("1");
    expect(screen.getByTestId("count-approved")).toHaveTextContent("4");
    expect(within(screen.getByTestId("approval-card-b")).getByTestId("age").className).toMatch(/red/);
    fireEvent.mouseDown(screen.getByRole("tab", { name: /Stale/ }), { button: 0 });
    await waitFor(() => expect(screen.queryByTestId("approval-card-a")).toBeNull());
    expect(screen.getByTestId("approval-card-b")).toBeInTheDocument();
  });

  it("approve removes the card and toasts", async () => {
    renderPage(<Approvals />);
    const card = await screen.findByTestId("approval-card-a");
    fireEvent.click(within(card).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(screen.queryByTestId("approval-card-a")).toBeNull());
    expect(approve).toHaveBeenCalledWith(["a-1"], 0);
    expect(await screen.findByText(/Approved 1 submission/)).toBeInTheDocument();
  });

  it("send back requires a note", async () => {
    renderPage(<Approvals />);
    const card = await screen.findByTestId("approval-card-a");
    fireEvent.click(within(card).getByRole("button", { name: "Send back" }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Send back" });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Note for the supervisor"), { target: { value: "Recount" } });
    expect(confirm).toBeEnabled();
    fireEvent.click(confirm);
    await waitFor(() => expect(sendBack).toHaveBeenCalledWith(["a-1"], "Recount"));
    await waitFor(() => expect(screen.queryByTestId("approval-card-a")).toBeNull());
  });

  it("selecting cards shows the floating pill and bulk approves", async () => {
    renderPage(<Approvals />);
    await screen.findByTestId("approval-card-a");
    expect(screen.queryByTestId("approval-action-pill")).toBeNull();
    fireEvent.click(screen.getByLabelText("Select Block 1 Pruning"));
    fireEvent.click(screen.getByLabelText("Select Block 2 Pruning"));
    const pill = await screen.findByTestId("approval-action-pill");
    expect(pill).toHaveTextContent("2 selected");
    fireEvent.click(within(pill).getByRole("button", { name: /Approve/ }));
    await waitFor(() => expect(approve).toHaveBeenCalledWith(["a-1", "b-1"], 0));
  });

  it("restores the card and toasts when approving fails", async () => {
    vi.mocked(approve).mockResolvedValue({ error: "Not allowed" });
    renderPage(<Approvals />);
    const card = await screen.findByTestId("approval-card-a");
    fireEvent.click(within(card).getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("Not allowed")).toBeInTheDocument();
    expect(screen.getByTestId("approval-card-a")).toBeInTheDocument();
  });

  it("sent back tab shows the note and resubmits edited quantities", async () => {
    renderPage(<Approvals />);
    await screen.findByTestId("approval-card-a");
    fireEvent.mouseDown(screen.getByRole("tab", { name: /Sent back/ }), { button: 0 });
    expect(await screen.findByTestId("review-note")).toHaveTextContent("Recount please");
    fireEvent.change(screen.getByLabelText("Qty for Alice"), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: /Resubmit/ }));
    await waitFor(() => expect(resubmit).toHaveBeenCalledWith(["s-1"], [{ name: "s-1", qty: 12 }]));
  });

  it("shows no pay: Work Management keeps it", async () => {
    renderPage(<Approvals />);
    await screen.findByTestId("approval-card-a");
    expect(screen.queryByText(/KES/)).toBeNull();
    expect(screen.queryByText(/Pay awaiting/i)).toBeNull();
    expect(screen.queryByText("Pay")).toBeNull();
  });

  it("shows an empty state", async () => {
    vi.mocked(listApprovals).mockImplementation(async () => ({ groups: [], counts: { Pending: 0, Approved: 0, "Sent Back": 0, stale: 0 }, stale_days: 2 }));
    renderPage(<Approvals />);
    expect(await screen.findByText(/Nothing waiting for approval/)).toBeInTheDocument();
  });

  it("Protocols tab shows the diff and approves", async () => {
    vi.mocked(approveProtocol).mockImplementation(async () => {
      vi.mocked(pendingProtocols).mockResolvedValue({ rows: [] });
      return { name: "Season v2" };
    });
    renderPage(<Approvals />);
    fireEvent.mouseDown(await screen.findByRole("tab", { name: /Protocols/ }), { button: 0 });
    const card = within(await screen.findByTestId("protocol-card-Season v2"));
    expect(card.getByText("Fertilise")).toBeInTheDocument();
    expect(within(card.getByTestId("diff-step-changed")).getByText("12")).toBeInTheDocument();
    expect(within(card.getByTestId("diff-step-changed")).getByTestId("diff-table")).toHaveTextContent("Key activities");
    fireEvent.click(card.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approveProtocol).toHaveBeenCalledWith("Season v2"));
    await waitFor(() => expect(screen.queryByTestId("protocol-card-Season v2")).toBeNull());
  });

  it("Protocols tab sends back with a required note", async () => {
    renderPage(<Approvals />);
    fireEvent.mouseDown(await screen.findByRole("tab", { name: /Protocols/ }), { button: 0 });
    fireEvent.click(await screen.findByRole("button", { name: "Send back" }));
    const send = (await screen.findAllByRole("button", { name: "Send back" })).pop()!;
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Note for the supervisor"), { target: { value: "Rate too high" } });
    fireEvent.click(send);
    await waitFor(() => expect(sendBackProtocol).toHaveBeenCalledWith("Season v2", "Rate too high"));
  });

  describe("two-step work approval", () => {
    const assistant = { is_assistant_manager: true };
    const manager = { is_manager: true, is_assistant_manager: false };

    it("an assistant lands on To check, lists the check queue and Check calls checkWork", async () => {
      vi.mocked(checkWork).mockImplementation(async (n) => (drop(n), { checked: n }));
      renderPage(<Approvals />, assistant);
      const card = await screen.findByTestId("approval-card-a");
      expect(screen.getByRole("tab", { name: /To check/ })).toHaveAttribute("data-state", "active");
      expect(listApprovals).toHaveBeenCalledWith("Test Crop", expect.objectContaining({ status: "Pending", queue: "check" }));
      fireEvent.click(within(card).getByRole("button", { name: "Check" }));
      await waitFor(() => expect(checkWork).toHaveBeenCalledWith(["a-1"]));
      expect(approve).not.toHaveBeenCalled();
      await waitFor(() => expect(screen.queryByTestId("approval-card-a")).toBeNull());
    });

    it("an assistant can send a card back from the check queue", async () => {
      renderPage(<Approvals />, assistant);
      const card = await screen.findByTestId("approval-card-a");
      expect(within(card).queryByRole("button", { name: "Approve" })).toBeNull();
      expect(within(card).getByRole("button", { name: "Send back" })).toBeInTheDocument();
    });

    it("a manager asks for the approve queue and sees Checked by on a checked card", async () => {
      lists.Pending = [group("c", { status: "Checked", checked_by: "ann@x.com", checked_by_name: "Ann Assistant", checked_at: "2026-10-26 12:00:00", needs_check: false })];
      renderPage(<Approvals />, manager);
      const card = await screen.findByTestId("approval-card-c");
      expect(listApprovals).toHaveBeenCalledWith("Test Crop", expect.objectContaining({ status: "Pending", queue: "approve" }));
      expect(within(card).getByText(/Checked by Ann Assistant/)).toBeInTheDocument();
      expect(screen.queryByRole("tab", { name: /To check/ })).toBeNull();
    });

    it("hides the Cycle changes tab from users who cannot read change requests", async () => {
      renderPage(<Approvals />, { can_read_cycle_requests: false });
      await screen.findByTestId("approval-card-a");
      expect(screen.queryByRole("tab", { name: /Cycle changes/ })).toBeNull();
    });

    it("approving a Not checked card confirms first, then sends unchecked_ok", async () => {
      lists.Pending = [group("n", { needs_check: true })];
      renderPage(<Approvals />, manager);
      const card = await screen.findByTestId("approval-card-n");
      expect(within(card).getByText("Not checked")).toBeInTheDocument();
      fireEvent.click(within(card).getByRole("button", { name: "Approve" }));
      expect(approve).not.toHaveBeenCalled();
      const dialog = await screen.findByRole("dialog");
      fireEvent.click(within(dialog).getByRole("button", { name: "Approve anyway" }));
      await waitFor(() => expect(approve).toHaveBeenCalledWith(["n-1"], 1));
    });

    it("cancelling the confirm approves nothing", async () => {
      lists.Pending = [group("n", { needs_check: true })];
      renderPage(<Approvals />, manager);
      const card = await screen.findByTestId("approval-card-n");
      fireEvent.click(within(card).getByRole("button", { name: "Approve" }));
      fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Cancel" }));
      expect(approve).not.toHaveBeenCalled();
      expect(screen.getByTestId("approval-card-n")).toBeInTheDocument();
    });

    it("tab badges count the queue, not every pending card", async () => {
      vi.mocked(listApprovals).mockImplementation(async () => ({
        groups: lists.Pending, counts: { ...counts, Pending: 9, queue: 2 }, stale_days: 2,
      }));
      renderPage(<Approvals />, assistant);
      await screen.findByTestId("approval-card-a");
      expect(screen.getByRole("tab", { name: /To check/ })).toHaveTextContent("2");
      expect(screen.getByRole("tab", { name: /To check/ })).not.toHaveTextContent("9");
    });
  });

  describe("Work Management", () => {
    it("shows nothing about it when it is not installed", async () => {
      renderPage(<Approvals />, { is_manager: true });
      const card = await screen.findByTestId("approval-card-a");
      expect(screen.queryByTestId("wm-banner")).toBeNull();
      expect(within(card).getByRole("button", { name: "Approve" })).toBeInTheDocument();
    });

    it("installed but not connected: advises, and approving still works", async () => {
      vi.mocked(pay.labourModeStatus).mockResolvedValue(labourMode("advice"));
      renderPage(<Approvals />, { is_manager: true });
      expect(await screen.findByText(/connect it so labour runs there/)).toBeInTheDocument();
      const card = await screen.findByTestId("approval-card-a");
      fireEvent.click(within(card).getByRole("button", { name: "Approve" }));
      await waitFor(() => expect(approve).toHaveBeenCalled());
    });

    it("connected: labour cards are read-only with the pointer; protocols still approve", async () => {
      vi.mocked(pay.labourModeStatus).mockResolvedValue(labourMode("connected"));
      vi.mocked(listApprovals).mockImplementation(async (_c, f) => ({
        groups: lists[f?.status ?? "Pending"], counts, stale_days: 2, labour_in_work_management: true,
      }));
      renderPage(<Approvals />, { is_manager: true, can_manage: true });
      const card = await screen.findByTestId("approval-card-a");
      expect(await screen.findByText("Labour is recorded in Work Management (and its app).")).toBeInTheDocument();
      expect(within(card).queryByRole("button", { name: "Approve" })).toBeNull();
      expect(within(card).queryByRole("button", { name: "Send back" })).toBeNull();
      expect(within(card).queryByRole("checkbox")).toBeNull();
      fireEvent.mouseDown(screen.getByRole("tab", { name: /Protocols/ }), { button: 0 });
      const proto = within(await screen.findByTestId("protocol-card-Season v2"));
      expect(screen.queryByTestId("wm-banner")).toBeNull();
      fireEvent.click(proto.getByRole("button", { name: "Approve" }));
      await waitFor(() => expect(approveProtocol).toHaveBeenCalledWith("Season v2"));
    });
  });
});
