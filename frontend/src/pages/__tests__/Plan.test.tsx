import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Boot, Crop, PlanTask } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  getPlan: vi.fn(),
  generatePlanWeek: vi.fn(),
  listUnits: vi.fn(),
  listOperations: vi.fn(),
  listCasualLabourers: vi.fn(),
  recordTaskWork: vi.fn(),
  savePlanTasks: vi.fn(),
  getSupervisorPlan: vi.fn(),
  saveSupervisorPlan: vi.fn(),
  copySupervisorPlan: vi.fn(),
  forwardPlanTasks: vi.fn(),
  listTaskProgress: vi.fn(),
  logTaskProgress: vi.fn(),
}));

vi.mock("@/lib/labourers-api", () => ({ listTeams: vi.fn() }));

vi.mock("@/lib/labourpay-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/labourpay-api")>()),
  labourModeStatus: vi.fn(),
  wmPlanStatus: vi.fn(),
  wmSendPlan: vi.fn(),
}));

import * as api from "@/lib/api";
import * as pay from "@/lib/labourpay-api";
import * as lab from "@/lib/labourers-api";
import { labourMode } from "./wm-fixtures";
import { CropProvider } from "@/lib/crops";
import { Plan } from "@/pages/Plan";

const crop: Crop = {
  name: "Avocado",
  crop_key: "avocado",
  accent_color: "#3f8f4f",
  icon_key: "avocado",
  unit_label: "Block",
  parent_unit_label: "Pivot",
  sub_unit_label: "Block",
  yield_uom: "kg",
};
const boot = (over: Partial<Boot> = {}): Boot => ({
  crops: [crop],
  farms: ["Mutara"],
  can_see_pay: true,
  can_plan: true,
  can_manage: false,
  ...over,
});

const task = (over: Partial<PlanTask>): PlanTask => ({
  name: "T1",
  unit: "Block A",
  cycle: null,
  operation: "OP-1",
  operation_name: "Pruning",
  planned_qty: 10,
  done_qty: 0,
  uom: "trees",
  due_date: "2026-10-27",
  supervisor: null,
  supervisor_name: null,
  status: "Open",
  deviation: null,
  protocol_ref: null,
  note: null,
  work: [],
  ...over,
});

const renderPlan = (b: Boot = boot()) =>
  render(
    <CropProvider crop={crop} boot={b}>
      <Plan />
    </CropProvider>,
  );

const mocked = vi.mocked(api);

beforeEach(() => {
  vi.resetAllMocks();
  mocked.listTaskProgress.mockResolvedValue([]);
  vi.mocked(pay.labourModeStatus).mockResolvedValue(labourMode("absent"));
  vi.mocked(pay.wmPlanStatus).mockResolvedValue({ connected: false, tasks: {} });
  mocked.listUnits.mockResolvedValue({ units: [] });
  mocked.listOperations.mockResolvedValue({ rows: [] });
  mocked.listCasualLabourers.mockResolvedValue({ people: [{ name: "EMP-1", employee_name: "Jane Wanjiru", image: null }] });
  vi.mocked(lab.listTeams).mockResolvedValue({ teams: [], can_edit: false });
});

describe("Plan", () => {
  it("shows an empty state with a generate button for an empty week", async () => {
    mocked.getPlan.mockResolvedValue({ plan: null, week_start: "2026-10-26", week_end: "2026-11-01", tasks: [] });
    renderPlan();
    expect(await screen.findByText(/Nothing planned for/)).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /Generate from protocols/ }).length).toBeGreaterThan(0);
  });

  it("groups tasks by unit and shows a Late badge", async () => {
    mocked.getPlan.mockResolvedValue({
      plan: "PLAN-1",
      week_start: "2026-10-26",
      week_end: "2026-11-01",
      tasks: [
        task({ name: "T1", deviation: "Late" }),
        task({ name: "T2", operation_name: "Spraying", status: "Done", done_qty: 10 }),
        task({ name: "T3", unit: "Block B", operation_name: "Weeding" }),
      ],
    });
    renderPlan();
    const a = await screen.findByRole("region", { name: "Block A" });
    expect(within(a).getByText("Pruning")).toBeTruthy();
    expect(within(a).getByText("Spraying")).toBeTruthy();
    expect(within(a).getByText("Late")).toBeTruthy();
    expect(within(a).getByText("1/2 done")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Block B" })).getByText("Weeding")).toBeTruthy();
  });

  it("shows the last progress log date on a task row", async () => {
    mocked.getPlan.mockResolvedValue({
      plan: "PLAN-1",
      week_start: "2026-10-26",
      week_end: "2026-11-01",
      tasks: [task({ name: "T1", last_progress_on: "2026-10-28" }), task({ name: "T2", operation_name: "Weeding" })],
    });
    renderPlan();
    const a = await screen.findByRole("region", { name: "Block A" });
    expect(within(a).getAllByTestId("last-progress")).toHaveLength(1);
    expect(within(a).getByTestId("last-progress").textContent).toMatch(/Last log/);
  });

  it("labels each task with its crop and variety and filters by crop in a section with crops", async () => {
    const fv: Crop = { ...crop, name: "Fruits & Vegetables", crop_key: "fruits-vegetables", has_field_crops: 1, field_crops: [] };
    mocked.getPlan.mockResolvedValue({
      plan: "PLAN-1",
      week_start: "2026-10-26",
      week_end: "2026-11-01",
      tasks: [
        task({ name: "T1", unit: "P1-B3", operation_name: "Weeding", field_crop: "Cabbage", variety: "Gloria F1", crop_label: "Cabbage (Gloria F1)" }),
        task({ name: "T2", unit: "P1-B4", operation_name: "Weeding", field_crop: "Potato", variety: "Shangi", crop_label: "Potato (Shangi)" }),
      ],
    });
    render(
      <CropProvider crop={fv} boot={{ ...boot(), crops: [fv] }}>
        <Plan />
      </CropProvider>,
    );
    expect(await screen.findByText("Cabbage (Gloria F1)")).toBeTruthy();
    expect(screen.getByText("Potato (Shangi)")).toBeTruthy();
    expect(screen.getByRole("combobox", { name: "Crop" }) ?? screen.getByText("Crop")).toBeTruthy();
  });

  it("names only the variety of a task in a section with a single crop", async () => {
    mocked.getPlan.mockResolvedValue({
      plan: "PLAN-1",
      week_start: "2026-10-26",
      week_end: "2026-11-01",
      tasks: [task({ name: "T1", unit: "B1", operation_name: "Pruning", field_crop: "Avocado", variety: "Hass", crop_label: "Hass" })],
    });
    renderPlan();
    expect((await screen.findByTestId("task-crop")).textContent).toBe("Hass");
  });

  it("shows pending quantity apart from done, with an awaiting-approval chip", async () => {
    mocked.getPlan.mockResolvedValue({
      plan: "PLAN-1",
      week_start: "2026-10-26",
      week_end: "2026-11-01",
      tasks: [task({ name: "T1", done_qty: 4, pending_qty: 3 }), task({ name: "T2", operation_name: "Weeding" })],
    });
    renderPlan();
    expect(await screen.findByText("Awaiting approval", { selector: "span" })).toBeTruthy();
    expect(screen.getByText("+3")).toBeTruthy();
    expect(document.querySelector("[data-pending]")).toBeTruthy();
  });

  it("totals quantities per unit of measure, never across, and shows no pay", async () => {
    mocked.getPlan.mockResolvedValue({
      plan: "PLAN-1",
      week_start: "2026-10-26",
      week_end: "2026-11-01",
      tasks: [
        task({ name: "T1", planned_qty: 20, done_qty: 6, uom: "Hectare", work: [{ name: "W1", plan_task: "T1", employee: "E", employee_name: "E", qty: 6, work_date: "2026-10-27", approval_status: "Approved" } as never] }),
        task({ name: "T2", unit: "Block B", operation_name: "Weeding", planned_qty: 400, done_qty: 100, pending_qty: 25.16, uom: "Tree" }),
      ],
    });
    renderPlan();
    await screen.findByText("Quantity done");
    expect(screen.getByText("100 Tree · 6 Hectare")).toBeTruthy();
    expect(screen.getByText(/of 400 Tree · 20 Hectare planned · 25.16 Tree awaiting approval/)).toBeTruthy();
    expect(screen.queryByText("106")).toBeNull();
    expect(screen.queryByText(/KES/)).toBeNull();
  });

  it("tick-off Save calls recordTaskWork with entries and updates the row", async () => {
    const t1 = task({ name: "T1" });
    mocked.getPlan.mockResolvedValue({ plan: "PLAN-1", week_start: "2026-10-26", week_end: "2026-11-01", tasks: [t1] });
    mocked.recordTaskWork.mockResolvedValue({ task: { ...t1, status: "Done", done_qty: 10 }, work: ["W1"] });
    renderPlan();
    fireEvent.click(await screen.findByText("Pruning"));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("radio", { name: "Done" }));
    fireEvent.click(within(dialog).getByRole("button", { name: /Add casual labourer/ }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Casual labourer" }));
    fireEvent.click(await screen.findByRole("option", { name: "Jane Wanjiru" }));
    fireEvent.change(within(dialog).getByLabelText(/Quantity/), { target: { value: "10" } });
    expect(within(dialog).queryByText(/Pay preview/)).toBeNull(); // no pay in production
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mocked.recordTaskWork).toHaveBeenCalledWith(
        "PLAN-1",
        "T1",
        "Done",
        [{ employee: "EMP-1", qty: 10 }],
        "",
        null,
        null, // no override reason
      ),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(mocked.getPlan.mock.calls.length).toBeGreaterThan(1)); // quiet refetch
  });

  it("tick-off shows the day's target next to the quantity and never asks for hours", async () => {
    const t1 = task({ name: "T1", daily_target: 60, target_uom: "trees" });
    mocked.getPlan.mockResolvedValue({ plan: "PLAN-1", week_start: "2026-10-26", week_end: "2026-11-01", tasks: [t1] });
    renderPlan();
    fireEvent.click(await screen.findByText("Pruning"));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /Add casual labourer/ }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Casual labourer" }));
    fireEvent.click(await screen.findByRole("option", { name: "Jane Wanjiru" }));
    expect(within(dialog).getByTestId("entry-target").textContent).toBe("target 60 trees");
    expect(within(dialog).queryByLabelText("Hours")).toBeNull();
  });

  it("tick-off disables Save and hints when a row has no quantity", async () => {
    const t1 = task({ name: "T1" });
    mocked.getPlan.mockResolvedValue({ plan: "PLAN-1", week_start: "2026-10-26", week_end: "2026-11-01", tasks: [t1] });
    renderPlan();
    fireEvent.click(await screen.findByText("Pruning"));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /Add casual labourer/ }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Casual labourer" }));
    fireEvent.click(await screen.findByRole("option", { name: "Jane Wanjiru" }));
    expect(within(dialog).getByText("Give each person the quantity they did.")).toBeTruthy();
    expect((within(dialog).getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(within(dialog).getByLabelText(/Quantity/), { target: { value: "3" } });
    expect((within(dialog).getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(false);
  });
});

describe("Plan tick-off with production teams", () => {
  const member = (employee: string, employee_name: string, active = true) => ({ employee, employee_name, image: null, active });
  const teamA = {
    name: "Team A", team_name: "Team A", enabled: true, farm: null, crop: "Avocado", team_leader: null, team_leader_name: null, member_count: 4,
    members: [member("EMP-1", "Jane Wanjiru"), member("EMP-2", "Peter Otieno"), member("EMP-3", "Old Hand", false), member("EMP-9", "Not Rostered")],
  };

  it("adds a team's active roster members not already listed, with quantities left empty", async () => {
    const t1 = task({ name: "T1", daily_target: 60, target_uom: "trees" });
    mocked.getPlan.mockResolvedValue({ plan: "PLAN-1", week_start: "2026-10-26", week_end: "2026-11-01", tasks: [t1] });
    mocked.listCasualLabourers.mockResolvedValue({
      people: [
        { name: "EMP-1", employee_name: "Jane Wanjiru", image: null },
        { name: "EMP-2", employee_name: "Peter Otieno", image: null, targets: { "OP-1": { target: 80, uom: "trees" } } },
        { name: "EMP-3", employee_name: "Old Hand", image: null },
      ],
    });
    vi.mocked(lab.listTeams).mockResolvedValue({ teams: [teamA], can_edit: false });
    mocked.recordTaskWork.mockResolvedValue({ task: { ...t1, status: "Done" }, work: ["W1", "W2"] });
    renderPlan();
    fireEvent.click(await screen.findByText("Pruning"));
    const dialog = await screen.findByRole("dialog");
    await waitFor(() => expect(lab.listTeams).toHaveBeenCalledWith({ crop: "Avocado", farm: "Mutara" }));
    // Jane is keyed first by hand
    fireEvent.click(within(dialog).getByRole("button", { name: /Add casual labourer/ }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Casual labourer" }));
    fireEvent.click(await screen.findByRole("option", { name: "Jane Wanjiru" }));
    fireEvent.change(within(dialog).getByLabelText(/Quantity/), { target: { value: "5" } });

    fireEvent.click(await within(dialog).findByRole("button", { name: "Add production team" }));
    fireEvent.click(await screen.findByRole("option", { name: "Team A (4)" }));
    const rows = within(dialog).getAllByTestId("entry-row");
    expect(rows).toHaveLength(2); // Jane kept, Peter added; inactive and off-roster people left out
    expect(rows[1]!.textContent).toContain("Peter Otieno");
    expect((within(rows[1]!).getByLabelText(/Quantity/) as HTMLInputElement).value).toBe("");
    expect(within(rows[1]!).getByTestId("entry-target").textContent).toBe("target 80 trees"); // own target kept
    expect(within(dialog).getByRole("status").textContent).toBe("Added 1 from Team A. 1 not on the roster left out.");
    expect((within(dialog).getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true);

    // a second time adds nobody
    fireEvent.click(within(dialog).getByRole("button", { name: "Add production team" }));
    fireEvent.click(await screen.findByRole("option", { name: "Team A (4)" }));
    expect(within(dialog).getAllByTestId("entry-row")).toHaveLength(2);
    expect(within(dialog).getByRole("status").textContent).toContain("Everyone in Team A is already listed.");

    fireEvent.change(within(rows[1]!).getByLabelText(/Quantity/), { target: { value: "7" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mocked.recordTaskWork).toHaveBeenCalledWith("PLAN-1", "T1", "Open", [{ employee: "EMP-1", qty: 5 }, { employee: "EMP-2", qty: 7 }], "", null, null),
    );
  });

  it("offers no team control when no team serves the task", async () => {
    mocked.getPlan.mockResolvedValue({ plan: "PLAN-1", week_start: "2026-10-26", week_end: "2026-11-01", tasks: [task({ name: "T1" })] });
    renderPlan();
    fireEvent.click(await screen.findByText("Pruning"));
    const dialog = await screen.findByRole("dialog");
    await waitFor(() => expect(lab.listTeams).toHaveBeenCalled());
    expect(within(dialog).queryByTestId("add-team")).toBeNull();
  });
});

describe("Plan and Work Management", () => {
  const plan = (tasks: PlanTask[]) => ({ plan: "PLAN-1", week_start: "2026-10-26", week_end: "2026-11-01", tasks });

  it("shows nothing about Work Management when it is not installed", async () => {
    mocked.getPlan.mockResolvedValue(plan([task({ name: "T1" })]));
    renderPlan();
    await screen.findByText("Pruning");
    expect(screen.queryByTestId("wm-banner")).toBeNull();
    expect(pay.wmPlanStatus).not.toHaveBeenCalled();
    expect(screen.queryByTestId("wm-task-line")).toBeNull();
  });

  it("advises connecting while the crew is still entered on the tick-off", async () => {
    vi.mocked(pay.labourModeStatus).mockResolvedValue(labourMode("advice"));
    mocked.getPlan.mockResolvedValue(plan([task({ name: "T1" })]));
    renderPlan();
    expect(await screen.findByText(/connect it so labour runs there/)).toBeTruthy();
    fireEvent.click(await screen.findByText("Pruning"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: /Add casual labourer/ })).toBeTruthy();
    expect(pay.wmPlanStatus).not.toHaveBeenCalled();
  });

  it("connected: reads WM's figures per task and leaves the crew out of the tick-off", async () => {
    vi.mocked(pay.labourModeStatus).mockResolvedValue(labourMode("connected"));
    vi.mocked(pay.wmPlanStatus).mockResolvedValue({
      connected: true,
      tasks: {
        T1: { planner: "WP-1", state: "In Progress", quantity: 10, fulfilled_qty: 4, confirmed: { quantity: 3, person_days: 2, amount: 1200 }, paid: { person_days: 1, amount: 600 } },
      },
    });
    const t1 = task({ name: "T1", wm_delivery_status: "created" });
    mocked.getPlan.mockResolvedValue(plan([t1]));
    mocked.recordTaskWork.mockResolvedValue({ task: { ...t1, status: "In Progress" }, work: [] });
    renderPlan();
    expect(await screen.findByText("Labour is recorded in Work Management (and its app).")).toBeTruthy();
    await waitFor(() => expect(pay.wmPlanStatus).toHaveBeenCalledWith("PLAN-1"));
    const line = await screen.findByTestId("wm-task-line");
    expect(line.textContent).toContain("In Progress");
    expect(line.textContent).toContain("fulfilled 4 trees");
    expect(line.textContent).toContain("confirmed 3 trees, 2 person-days");
    expect(line.textContent).toContain("paid 1 person-days");

    fireEvent.click(screen.getByText("Pruning"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).queryByRole("button", { name: /Add casual labourer/ })).toBeNull();
    expect(within(dialog).getByTestId("tick-wm-note")).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("radio", { name: "In Progress" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(mocked.recordTaskWork).toHaveBeenCalledWith("PLAN-1", "T1", "In Progress", [], "", null, null));
  });

  it("connected: shows a refused send and lets a manager send the plan again", async () => {
    vi.mocked(pay.labourModeStatus).mockResolvedValue(labourMode("connected"));
    vi.mocked(pay.wmPlanStatus).mockResolvedValue({ connected: true, tasks: {} });
    vi.mocked(pay.wmSendPlan).mockResolvedValue({ sent: 1, results: [] });
    mocked.getPlan.mockResolvedValue(
      plan([task({ name: "T1", wm_delivery_status: "refused", wm_delivery_message: "No WM activity for Pruning" }), task({ name: "T2", operation_name: "Weeding", wm_delivery_status: "created" })]),
    );
    renderPlan(boot({ is_manager: true }));
    expect((await screen.findByTestId("wm-task-failed")).textContent).toContain("No WM activity for Pruning");
    const bar = screen.getByTestId("wm-failed-bar");
    expect(bar.textContent).toContain("1 task has not reached Work Management");
    fireEvent.click(within(bar).getByRole("button", { name: "Send to Work Management" }));
    await waitFor(() => expect(pay.wmSendPlan).toHaveBeenCalledWith("PLAN-1"));
  });

  it("connected: no send action for someone who is not a manager", async () => {
    vi.mocked(pay.labourModeStatus).mockResolvedValue(labourMode("connected", { can_manage: false }));
    vi.mocked(pay.wmPlanStatus).mockResolvedValue({ connected: true, tasks: {} });
    mocked.getPlan.mockResolvedValue(plan([task({ name: "T1", wm_delivery_status: "error", wm_delivery_message: "Timeout" })]));
    renderPlan();
    expect(await screen.findByTestId("wm-task-failed")).toBeTruthy();
    expect(screen.queryByTestId("wm-failed-bar")).toBeNull();
  });
});

describe("Plan for a crop without cycles", () => {
  it("offers no protocol generation and adds tasks without a cycle", async () => {
    mocked.getPlan.mockResolvedValue({ plan: null, week_start: "2026-10-26", week_end: "2026-11-01", tasks: [] });
    const nursery: Crop = { ...crop, name: "Nursery", crop_key: "nursery", unit_label: "Bed", uses_crop_cycles: 0 };
    render(
      <CropProvider crop={nursery} boot={boot({ crops: [nursery] })}>
        <Plan />
      </CropProvider>,
    );
    expect(await screen.findByText(/Nothing planned for/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Generate from protocols/ })).toBeNull();
  });

  describe("plan approval", () => {
    const week = { plan: "PLAN-1", week_start: "2026-10-26", week_end: "2026-11-01" };
    const awaiting = [
      task({ name: "T1", awaiting_approval: 1, assigned_by: "ann@x.com" }),
      task({ name: "T2", operation_name: "Spraying", awaiting_approval: 1, assigned_by: "ann@x.com" }),
      task({ name: "T3", operation_name: "Weeding" }),
    ];

    it("marks awaiting rows with a badge", async () => {
      mocked.getPlan.mockResolvedValue({ ...week, tasks: awaiting });
      renderPlan(boot({ is_manager: false }));
      expect((await screen.findAllByTestId("task-awaiting-approval")).length).toBe(2);
      expect(screen.queryByTestId("awaiting-approval-bar")).toBeNull();
    });

    it("a manager sees the bar and Approve & forward sends the plan", async () => {
      mocked.getPlan.mockResolvedValue({ ...week, tasks: awaiting });
      mocked.forwardPlanTasks.mockResolvedValue({ forwarded: ["T1", "T2"] });
      renderPlan(boot({ is_manager: true }));
      const bar = await screen.findByTestId("awaiting-approval-bar");
      expect(bar.textContent).toMatch(/2 awaiting approval/);
      fireEvent.click(within(bar).getByRole("button", { name: "Approve & forward" }));
      await waitFor(() => expect(mocked.forwardPlanTasks).toHaveBeenCalledWith("PLAN-1"));
    });

    it("shows the error when forwarding fails", async () => {
      mocked.getPlan.mockResolvedValue({ ...week, tasks: awaiting });
      mocked.forwardPlanTasks.mockResolvedValue({ error: "Managers only" });
      renderPlan(boot({ is_manager: true }));
      fireEvent.click(within(await screen.findByTestId("awaiting-approval-bar")).getByRole("button", { name: "Approve & forward" }));
      expect(await screen.findByText("Managers only")).toBeTruthy();
    });
  });
});

describe("Plan: past planned date and key activities", () => {
  const week = { plan: "PLAN-1", week_start: "2026-10-26", week_end: "2026-11-01" };

  it("greys a past-planned task with a badge, no actions, and counts it apart", async () => {
    mocked.getPlan.mockResolvedValue({
      ...week,
      tasks: [
        task({ name: "T1", past_planned: 1, protocol_ref: "CY-1:r1:k", is_key: true }),
        task({ name: "T2", operation_name: "Spraying", status: "Done", done_qty: 10 }),
      ],
    });
    renderPlan(boot({ can_reschedule: true }));
    const row = await screen.findByTestId("task-past-planned");
    expect(within(row).getByTestId("past-planned").textContent).toBe("Past planned date");
    expect(row.className).toMatch(/opacity-60/);
    // the reschedule menu shows on the live task only: the past row keeps just its own (read-only) open button
    expect(within(row).getAllByRole("button").length).toBe(1);
    const live = screen.getByText("Spraying").closest("li") as HTMLElement;
    expect(within(live).getAllByRole("button").length).toBeGreaterThan(1);
    // summary: the live task is the only one counted; the past one is listed apart
    expect(screen.getByText("100%")).toBeTruthy();
    expect(screen.getByText(/1 of 1 tasks · 1 past planned date \(read only\)/)).toBeTruthy();
  });

  it("opens a past-planned task read only: no status, crew, note or save", async () => {
    mocked.getPlan.mockResolvedValue({ ...week, tasks: [task({ name: "T1", past_planned: 1 })] });
    renderPlan();
    fireEvent.click(await screen.findByText("Pruning"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByTestId("tick-past-note").textContent).toMatch(/past its planned date and is read only/);
    expect(within(dialog).queryByRole("radio")).toBeNull();
    expect(within(dialog).queryByRole("button", { name: "Save" })).toBeNull();
    expect(within(dialog).queryByRole("button", { name: /Log progress/ })).toBeNull();
    expect(within(dialog).queryByLabelText("Note")).toBeNull();
  });

  it("stars a key-activity task in the row and the tick-off header", async () => {
    mocked.getPlan.mockResolvedValue({
      ...week,
      tasks: [
        task({ name: "T1", protocol_ref: "CY-1:r1:k", is_key: true }),
        task({ name: "T2", operation_name: "Spraying", protocol_ref: "CY-1:r2:0", is_key: false }),
      ],
    });
    renderPlan();
    await screen.findByText("Pruning");
    const stars = screen.getAllByTestId("key-star");
    expect(stars.length).toBe(1);
    expect(stars[0].getAttribute("aria-label")).toBe("Key activity");
    expect(stars[0].closest("li")?.textContent).toMatch(/Pruning/);
    fireEvent.click(screen.getByText("Pruning"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByTestId("key-star")).toBeTruthy();
  });

  it("asks before generating a past week and says its tasks are read only", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      vi.setSystemTime(new Date("2026-11-04T09:00:00"));
      mocked.getPlan.mockResolvedValue({ plan: null, week_start: "2026-11-02", week_end: "2026-11-08", tasks: [] });
      mocked.generatePlanWeek.mockResolvedValue({ name: "PLAN-1", created: 2, skipped: [], past_week: true });
      renderPlan();
      await screen.findByText(/Nothing planned for/);
      vi.setSystemTime(new Date("2026-11-20T09:00:00")); // the week on screen is now past
      fireEvent.click(screen.getAllByRole("button", { name: /Generate from protocols/ })[0]);
      const dialog = await screen.findByRole("dialog");
      expect(within(dialog).getByText(/Tasks for a past week are created read-only/)).toBeTruthy();
      expect(mocked.generatePlanWeek).not.toHaveBeenCalled();
      fireEvent.click(within(dialog).getByRole("button", { name: "Generate read-only tasks" }));
      await waitFor(() => expect(mocked.generatePlanWeek).toHaveBeenCalledTimes(1));
    } finally {
      vi.useRealTimers();
    }
  });

  it("generates the current week without asking", async () => {
    mocked.getPlan.mockResolvedValue({ plan: null, week_start: "2026-10-26", week_end: "2026-11-01", tasks: [] });
    mocked.generatePlanWeek.mockResolvedValue({ name: "PLAN-1", created: 0, skipped: [] });
    renderPlan();
    await screen.findByText(/Nothing planned for/);
    fireEvent.click(screen.getAllByRole("button", { name: /Generate from protocols/ })[0]);
    await waitFor(() => expect(mocked.generatePlanWeek).toHaveBeenCalledTimes(1));
    expect(screen.queryByText(/Tasks for a past week are created read-only/)).toBeNull();
  });
});
