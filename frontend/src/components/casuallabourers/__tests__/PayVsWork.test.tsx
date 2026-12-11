import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ToastProvider } from "@/components/Toast";
import type { Boot, Crop } from "@/lib/api";

vi.mock("@/lib/api", () => ({ listOperations: vi.fn().mockResolvedValue({ rows: [] }) }));
vi.mock("@/lib/payvswork-api", () => ({ payVsWork: vi.fn() }));
vi.mock("@/lib/people-api", () => ({ supervisorPeople: vi.fn(), labourerPeople: vi.fn() }));
vi.mock("@/lib/labourers-api", () => ({
  getSupervisorOptions: vi.fn().mockResolvedValue([]),
  getLabourerDetail: vi.fn(),
  candidateEmployees: vi.fn(),
  addLabourers: vi.fn(),
  saveLabourer: vi.fn(),
  removeLabourer: vi.fn(),
  listTeams: vi.fn(() => Promise.resolve({ teams: [], can_edit: false })),
}));
vi.mock("@/lib/frappe", async (orig) => ({ ...(await orig<typeof import("@/lib/frappe")>()), searchLink: vi.fn().mockResolvedValue([]) }));

import { PayVsWork, differenceWord, signedKes } from "@/components/casuallabourers/PayVsWork";
import { CropProvider } from "@/lib/crops";
import { setLabourTerm } from "@/lib/labour-term";
import * as lab from "@/lib/labourers-api";
import { payVsWork, type PayRow, type PayVsWork as PayData } from "@/lib/payvswork-api";
import * as people from "@/lib/people-api";
import { CasualLabourers } from "@/pages/CasualLabourers";

const crop: Crop = {
  name: "Avocado", crop_key: "avocado", accent_color: "#3f8f4f", icon_key: "avocado", unit_label: "Block",
  parent_unit_label: "Pivot", sub_unit_label: "Block", yield_uom: "kg",
};

const row = (o: Partial<PayRow> & { employee: string; employee_name: string }): PayRow => ({
  days: 3, entries: 3, qty_by_uom: [{ uom: "Row", qty: 30 }], earned: 300, priced_entries: 3, unpriced_entries: 0, unpriced: [],
  operations: [], paid: 250, difference: 50, status: "priced", ...o,
});

const DATA: PayData = {
  from_date: "2026-11-02", to_date: "2026-11-29", paid_available: true, paid_note: null,
  units: [
    { name: "B1", label: "Block 1", farm: "Mutara", is_group: 0, retired: false },
    { name: "K1", label: "Block K1", farm: "Kitale", is_group: 0, retired: false },
  ],
  farms: ["Kitale", "Mutara"],
  rows: [
    row({ employee: "E1", employee_name: "Jane Wanjiru" }),
    row({ employee: "E2", employee_name: "Peter Otieno", earned: null, priced_entries: 0, unpriced_entries: 2, unpriced: ["Scouting"], paid: 400, difference: null, status: "no_rate" }),
    row({ employee: "E3", employee_name: "Mary Njeri", earned: 100, unpriced_entries: 1, unpriced: ["Scouting"], paid: 160, difference: -60, status: "partly_priced" }),
  ],
  totals: { people: 3, earned: 400, paid: 810, difference: -10, entries: 9, unpriced_entries: 3 },
};

afterEach(() => setLabourTerm(null));

describe("signed money", () => {
  it("says which way a difference goes", () => {
    expect(signedKes(50)).toBe("+KES 50");
    expect(signedKes(-60)).toBe("−KES 60");
    expect(signedKes(null)).toBe("—");
    expect(differenceWord(50)).toBe("work warrants more");
    expect(differenceWord(-1)).toBe("paid above the work");
    expect(differenceWord(0)).toBe("matches");
  });
});

describe("PayVsWork", () => {
  beforeEach(() => {
    vi.mocked(payVsWork).mockReset();
  });

  it("shows earned, paid and the difference per person, with totals; no rate is not zero", async () => {
    vi.mocked(payVsWork).mockResolvedValue(DATA);
    const onLoaded = vi.fn();
    render(<PayVsWork crop="Avocado" from="2026-11-02" to="2026-11-29" farm="Mutara" onLoaded={onLoaded} />);
    const jane = await screen.findByTestId("pay-row-E1");
    expect(payVsWork).toHaveBeenCalledWith("Avocado", "2026-11-02", "2026-11-29", "Mutara", "");
    expect(onLoaded).toHaveBeenCalledWith(DATA);
    expect(jane.textContent).toContain("KES 300");
    expect(jane.textContent).toContain("KES 250");
    expect(jane.textContent).toContain("+KES 50");
    expect(jane.textContent).toContain("work warrants more");
    const peter = screen.getByTestId("pay-row-E2");
    expect(within(peter).getByText("no rate")).toBeTruthy();
    expect(peter.textContent).not.toContain("KES 0");
    expect(peter.textContent).toContain("KES 400");
    const mary = screen.getByTestId("pay-row-E3");
    expect(mary.textContent).toContain("1 entry with no rate");
    expect(mary.textContent).toContain("−KES 60");
    const totals = screen.getByTestId("pay-totals");
    expect(totals.textContent).toContain("KES 400");
    expect(totals.textContent).toContain("KES 810");
    expect(totals.textContent).toContain("−KES 10");
  });

  it("without Work Management shows earned only and says paid is not available", async () => {
    vi.mocked(payVsWork).mockResolvedValue({
      ...DATA,
      paid_available: false,
      paid_note: "What was paid is not available: Work Management is not installed.",
      rows: [row({ employee: "E1", employee_name: "Jane Wanjiru", paid: null, difference: null })],
      totals: { ...DATA.totals, paid: null, difference: null },
    });
    render(<PayVsWork crop="Avocado" from="2026-11-02" to="2026-11-29" />);
    expect((await screen.findByRole("status")).textContent).toMatch(/Work Management is not installed/);
    const jane = screen.getByTestId("pay-row-E1");
    expect(jane.textContent).toContain("KES 300");
    expect(jane.textContent).toContain("not available");
  });

  it("uses the farm's own word and opens a person", async () => {
    setLabourTerm({ plural: "Value Adders", singular: "Value Adder" });
    vi.mocked(payVsWork).mockResolvedValue(DATA);
    const onOpen = vi.fn();
    render(<PayVsWork crop="Avocado" from="2026-11-02" to="2026-11-29" onOpen={onOpen} />);
    await screen.findByTestId("pay-row-E1");
    expect(screen.getByRole("columnheader", { name: "Value adder" })).toBeTruthy();
    expect(screen.getByTestId("pay-totals").textContent).toContain("3 value adders");
    expect(document.body.textContent).not.toMatch(/casual labourer/i);
    fireEvent.click(screen.getByRole("button", { name: "Peter Otieno" }));
    expect(onOpen).toHaveBeenCalledWith(expect.objectContaining({ employee: "E2" }));
  });

  it("shows the error and tries again", async () => {
    vi.mocked(payVsWork).mockResolvedValueOnce({ error: "You may not see pay figures." }).mockResolvedValueOnce(DATA);
    render(<PayVsWork crop="Avocado" from="2026-11-02" to="2026-11-29" />);
    expect((await screen.findByRole("alert")).textContent).toContain("You may not see pay figures.");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByTestId("pay-row-E1");
  });
});

describe("Casual labourers page, pay against work", () => {
  const renderPage = (canSeePay: boolean) => {
    const boot: Boot = { crops: [crop], farms: ["Mutara"], can_see_pay: canSeePay, can_plan: true, can_manage: true };
    return render(
      <TooltipProvider>
        <ToastProvider>
          <CropProvider crop={crop} boot={boot}>
            <CasualLabourers />
          </CropProvider>
        </ToastProvider>
      </TooltipProvider>,
    );
  };

  beforeEach(() => {
    vi.mocked(payVsWork).mockReset();
    vi.mocked(payVsWork).mockResolvedValue(DATA);
    vi.mocked(lab.getSupervisorOptions).mockResolvedValue([]);
    vi.mocked(lab.getLabourerDetail).mockResolvedValue({ error: "x" });
    vi.mocked(people.labourerPeople).mockResolvedValue({ from: "2026-11-02", to: "2026-11-29", weeks: [], workdays: 20, medians: {}, people: [] });
  });

  it("is a tab for pay roles, with farm and unit filters, and rows open the person", async () => {
    renderPage(true);
    const tab = await screen.findByRole("tab", { name: "Pay against work" });
    fireEvent.mouseDown(tab);
    fireEvent.click(tab);
    await screen.findByTestId("pay-row-E1");
    fireEvent.click(await screen.findByRole("combobox", { name: /Farm/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Mutara" }));
    await waitFor(() => expect(payVsWork).toHaveBeenLastCalledWith("Avocado", expect.any(String), expect.any(String), "Mutara", ""));
    fireEvent.click(await screen.findByRole("combobox", { name: /Block/ }));
    expect(screen.queryByRole("option", { name: "Block K1" })).toBeNull(); // another farm's block
    fireEvent.click(await screen.findByRole("option", { name: "Block 1" }));
    await waitFor(() => expect(payVsWork).toHaveBeenLastCalledWith("Avocado", expect.any(String), expect.any(String), "Mutara", "B1"));
    fireEvent.click(await screen.findByTestId("pay-row-E3"));
    await waitFor(() => expect(lab.getLabourerDetail).toHaveBeenCalledWith("Avocado", "E3", expect.any(String), expect.any(String)));
  });

  it("is not offered to viewers who may not see pay", async () => {
    renderPage(false);
    await waitFor(() => expect(people.labourerPeople).toHaveBeenCalled());
    expect(screen.queryByRole("tab", { name: "Pay against work" })).toBeNull();
    expect(payVsWork).not.toHaveBeenCalled();
  });
});
