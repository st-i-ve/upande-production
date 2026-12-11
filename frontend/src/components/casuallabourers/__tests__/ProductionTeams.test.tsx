import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ToastProvider } from "@/components/Toast";
import type { Boot, Crop } from "@/lib/api";

vi.mock("@/lib/api", () => ({ listOperations: vi.fn() }));
vi.mock("@/lib/people-api", () => ({ supervisorPeople: vi.fn(), labourerPeople: vi.fn() }));
vi.mock("@/lib/labourers-api", () => ({
  getSupervisorOptions: vi.fn(),
  getLabourerDetail: vi.fn(),
  candidateEmployees: vi.fn(),
  addLabourers: vi.fn(),
  saveLabourer: vi.fn(),
  removeLabourer: vi.fn(),
  listTeams: vi.fn(),
  saveTeam: vi.fn(),
  deleteTeam: vi.fn(),
}));
vi.mock("@/lib/frappe", async (orig) => ({ ...(await orig<typeof import("@/lib/frappe")>()), searchLink: vi.fn().mockResolvedValue([]) }));

import { listOperations } from "@/lib/api";
import * as lab from "@/lib/labourers-api";
import * as people from "@/lib/people-api";
import { CropProvider } from "@/lib/crops";
import { CasualLabourers } from "@/pages/CasualLabourers";

const crop: Crop = {
  name: "Avocado", crop_key: "avocado", accent_color: "#3f8f4f", icon_key: "avocado", unit_label: "Block",
  parent_unit_label: "Pivot", sub_unit_label: "Block", yield_uom: "kg", farms: ["Mutara", "Kibos"],
};
const herbs: Crop = { ...crop, name: "Herbs", crop_key: "herbs" };
const boot: Boot = { crops: [crop, herbs], farms: ["Mutara", "Kibos"], can_see_pay: false, can_plan: true, can_manage: true };

const person = (o: Partial<people.LabourerPerson> & { employee: string; employee_name: string }): people.LabourerPerson => ({
  image: null, active: true, supervisor: "S1", supervisor_name: "Grace W", crew: null, teams: [], last_worked: "2026-11-25", output_uom: "Tree",
  metrics: { days_worked: 5, tasks: 4, entries: 6, output_per_day: 48, output_vs_peers: 120, sent_back: 0, sent_back_pct: 0, attendance_pct: 25 },
  scores: { attendance: 25, output: 60, quality: 83.3 },
  flags: [], where_blocks: [], where_activities: [], weekly: [],
  ...o,
});
const member = (employee: string, employee_name: string, active = true) => ({ employee, employee_name, image: null, active });
const teamA: lab.ProductionTeam = {
  name: "Pruning A", team_name: "Pruning A", enabled: true, farm: "Mutara", crop: "Avocado", team_leader: "S1", team_leader_name: "Grace W",
  member_count: 2, members: [member("E1", "Jane Wanjiru"), member("E5", "Mary Njeri")],
};
const teamB: lab.ProductionTeam = {
  name: "Weeding B", team_name: "Weeding B", enabled: true, farm: null, crop: null, team_leader: null, team_leader_name: null, member_count: 0, members: [],
};

const renderIt = () =>
  render(
    <TooltipProvider>
      <ToastProvider>
        <CropProvider crop={crop} boot={boot}>
          <CasualLabourers />
        </CropProvider>
      </ToastProvider>
    </TooltipProvider>,
  );

async function openTeamsTab() {
  renderIt();
  await screen.findByTestId("labourer-record");
  fireEvent.mouseDown(screen.getByRole("tab", { name: "Production teams" }));
  fireEvent.click(screen.getByRole("tab", { name: "Production teams" }));
  return screen.findByTestId("production-teams");
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(listOperations).mockResolvedValue({ rows: [] } as never);
  vi.mocked(lab.getSupervisorOptions).mockResolvedValue([{ name: "S9", employee_name: "Otto Leader", user: null }]);
  vi.mocked(people.labourerPeople).mockResolvedValue({
    from: "2026-11-02", to: "2026-11-27", weeks: [], workdays: 20, medians: {},
    people: [
      person({ employee: "E1", employee_name: "Jane Wanjiru", crew: "Pruning A", teams: ["Pruning A"] }),
      person({ employee: "E5", employee_name: "Mary Njeri", crew: "Pruning A", teams: ["Pruning A"] }),
      person({ employee: "E6", employee_name: "Paul Mwangi" }),
    ],
  });
  vi.mocked(lab.listTeams).mockResolvedValue({ teams: [teamA, teamB], can_edit: true });
  vi.mocked(lab.saveTeam).mockResolvedValue({ name: "X" });
  vi.mocked(lab.deleteTeam).mockResolvedValue({ deleted: "Pruning A" });
  vi.mocked(lab.saveLabourer).mockResolvedValue({ name: "E1" });
  vi.mocked(lab.candidateEmployees).mockResolvedValue({
    people: [{ name: "E3", employee_name: "Achieng Awino", department: null, designation: "Casual Labourer", image: null }],
    departments: [],
    designations: ["Casual Labourer"],
  });
  vi.mocked(lab.addLabourers).mockResolvedValue({ added: ["E3"], skipped: [] });
});

describe("Casual labourers: production team wording", () => {
  it("shows a person's production team, never a crew", async () => {
    renderIt();
    const record = await screen.findByTestId("labourer-record");
    expect(within(record).getByText("Production team")).toBeTruthy();
    expect(within(record).getByText("Pruning A")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/\bcrew\b/i);
  });
});

describe("Production teams tab", () => {
  it("lists the teams for the crop group with leader, farm, crop group and members", async () => {
    const tab = await openTeamsTab();
    const a = within(await within(tab).findByTestId("team-row-Pruning A"));
    expect(a.getByText("Grace W")).toBeTruthy();
    expect(a.getByText("Mutara")).toBeTruthy();
    expect(a.getByText("Avocado")).toBeTruthy();
    expect(a.getByText("2")).toBeTruthy();
    expect(a.getByText("In use")).toBeTruthy();
    const b = within(within(tab).getByTestId("team-row-Weeding B"));
    expect(b.getByText("Every farm")).toBeTruthy();
    expect(b.getByText("Every crop group")).toBeTruthy();
    expect(lab.listTeams).toHaveBeenCalledWith({ crop: "Avocado", farm: "", search: "", includeDisabled: false });
    // no period or Add labourers on this tab
    expect(screen.queryByRole("button", { name: /Add labourers/ })).toBeNull();
    expect(screen.getByRole("button", { name: /New team/ })).toBeTruthy();
  });

  it("searches, filters by farm and shows teams not in use", async () => {
    await openTeamsTab();
    fireEvent.change(screen.getByPlaceholderText("Search teams"), { target: { value: "prun" } });
    await waitFor(() => expect(lab.listTeams).toHaveBeenCalledWith(expect.objectContaining({ search: "prun" })));
    fireEvent.click(screen.getByRole("button", { name: /Show not in use/ }));
    await waitFor(() => expect(lab.listTeams).toHaveBeenCalledWith(expect.objectContaining({ search: "prun", includeDisabled: true })));
    fireEvent.click(screen.getByRole("combobox", { name: /Farm/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Kibos" }));
    await waitFor(() => expect(lab.listTeams).toHaveBeenCalledWith(expect.objectContaining({ farm: "Kibos" })));
  });

  it("adds a team with members picked from the roster", async () => {
    await openTeamsTab();
    fireEvent.click(screen.getByRole("button", { name: /New team/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("New production team")).toBeTruthy();
    fireEvent.change(within(dialog).getByLabelText("Team name"), { target: { value: "Harvest C" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Members" }));
    fireEvent.change(await screen.findByPlaceholderText("Type to search…"), { target: { value: "E6" } });
    fireEvent.click(await screen.findByRole("option", { name: "Paul Mwangi (E6)" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Members" }));
    fireEvent.click(await screen.findByRole("option", { name: "Jane Wanjiru (E1)" }));
    expect(within(dialog).getByText("Members (2)")).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove Paul Mwangi" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Team leader" }));
    fireEvent.click(await screen.findByRole("option", { name: "Otto Leader (S9)" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Add team" }));
    await waitFor(() =>
      expect(lab.saveTeam).toHaveBeenCalledWith({
        name: null, team_name: "Harvest C", enabled: true, farm: "", crop: "Avocado", team_leader: "S9", members: ["E1"],
      }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("edits a team: renames it, removes a member and takes it out of use", async () => {
    const tab = await openTeamsTab();
    fireEvent.click(within(await within(tab).findByTestId("team-row-Pruning A")).getByRole("button", { name: "Pruning A" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Mary Njeri")).toBeTruthy();
    fireEvent.change(within(dialog).getByLabelText("Team name"), { target: { value: "Pruning Alpha" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove Mary Njeri" }));
    fireEvent.click(within(dialog).getByRole("switch", { name: "In use" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(lab.saveTeam).toHaveBeenCalledWith({
        name: "Pruning A", team_name: "Pruning Alpha", enabled: false, farm: "Mutara", crop: "Avocado", team_leader: "S1", members: ["E1"],
      }),
    );
  });

  it("deletes a team after asking", async () => {
    const tab = await openTeamsTab();
    fireEvent.click(await within(tab).findByTestId("team-row-Pruning A"));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /Delete team/ }));
    expect(lab.deleteTeam).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Yes, delete" }));
    await waitFor(() => expect(lab.deleteTeam).toHaveBeenCalledWith("Pruning A"));
  });

  it("is read-only without edit rights", async () => {
    vi.mocked(lab.listTeams).mockResolvedValue({ teams: [teamA], can_edit: false });
    const tab = await openTeamsTab();
    expect(screen.queryByRole("button", { name: /New team/ })).toBeNull();
    fireEvent.click(await within(tab).findByTestId("team-row-Pruning A"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).queryByRole("button", { name: "Save" })).toBeNull();
    expect(within(dialog).queryByRole("button", { name: /Delete team/ })).toBeNull();
    expect(within(dialog).queryByRole("button", { name: /Remove/ })).toBeNull();
    expect((within(dialog).getByLabelText("Team name") as HTMLInputElement).disabled).toBe(true);
    expect(within(dialog).getAllByRole("button", { name: "Close" })).toHaveLength(2); // ours and the corner x
  });
});

describe("Labourer teams", () => {
  const detail: lab.LabourerDetail = {
    employee: "E1", employee_name: "Jane Wanjiru", department: null, designation: "Casual Labourer", image: null, on_roster: true, active: true,
    supervisor: "S1", supervisor_name: "Grace W", crew: "Pruning A", teams: ["Pruning A"],
    kpis: { days_worked: 0, entries: 0, qty_by_uom: [], target_days: 0, met_days: 0, hit_rate: null, avg_vs_target: null },
    by_operation: [], daily: [], recent: [], pending_entries: 0, targets: [],
  };

  it("sets a labourer's production teams from Manage", async () => {
    vi.mocked(lab.getLabourerDetail).mockResolvedValue(detail);
    renderIt();
    await screen.findByTestId("labourer-record");
    fireEvent.click(screen.getByRole("button", { name: /Manage/ }));
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByText("Production teams");
    expect(within(dialog).queryByText(/crew/i)).toBeNull();
    expect(within(dialog).getByText("Pruning A")).toBeTruthy();
    fireEvent.click(await within(dialog).findByRole("button", { name: "Production teams" }));
    fireEvent.click(await screen.findByRole("option", { name: "Weeding B" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save teams" }));
    await waitFor(() => expect(lab.saveLabourer).toHaveBeenCalledWith("E1", { teams: ["Pruning A", "Weeding B"] }));
  });

  it("puts new labourers in an existing team", async () => {
    renderIt();
    await screen.findByTestId("labourer-record");
    fireEvent.click(screen.getByRole("button", { name: /Add labourers/ }));
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByText("Achieng Awino");
    expect(within(dialog).queryByText(/crew/i)).toBeNull();
    fireEvent.click(within(dialog).getByLabelText("Achieng Awino"));
    await waitFor(() => expect(lab.listTeams).toHaveBeenCalledWith({ crop: "Avocado" }));
    fireEvent.click(within(dialog).getByRole("combobox", { name: "Production team" }));
    fireEvent.click(await screen.findByRole("option", { name: "Weeding B" }));
    fireEvent.click(within(dialog).getByRole("button", { name: /Add 1 to roster/ }));
    await waitFor(() => expect(lab.addLabourers).toHaveBeenCalledWith(["E3"], null, "Weeding B"));
  });
});
