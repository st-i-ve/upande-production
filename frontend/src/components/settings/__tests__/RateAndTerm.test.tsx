import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/Toast";

vi.mock("@/lib/api", () => ({ saveOperation: vi.fn() }));
vi.mock("@/lib/labourpay-api", () => ({ saveLabourSettings: vi.fn() }));

import { LabourTermForm } from "@/components/settings/LabourTermForm";
import { OperationsTable, rateText } from "@/components/settings/OperationsTable";
import { saveOperation } from "@/lib/api";
import { labourTerm, setLabourTerm } from "@/lib/labour-term";
import { saveLabourSettings } from "@/lib/labourpay-api";

const OPS = [
  { name: "OP-1", operation_name: "Weeding", category: "Weeding", work_uom: "Row", default_rate: 12.5, daily_target: 40, activity_type: "Cultural" },
  { name: "OP-2", operation_name: "Scouting", category: "Other", work_uom: "Row", default_rate: 0, activity_type: "Cultural" },
];

const wrap = (ui: React.ReactNode) => render(<ToastProvider>{ui}</ToastProvider>);

afterEach(() => setLabourTerm(null));

describe("operation rate per unit", () => {
  beforeEach(() => {
    vi.mocked(saveOperation).mockReset();
    vi.mocked(saveOperation).mockResolvedValue({ name: "OP-1" } as never);
  });

  it("reads as money per work unit, a dash when there is none", () => {
    expect(rateText(12.5, "Row")).toBe("KES 12.50 / Row");
    expect(rateText(0, "Row")).toBe("—");
    expect(rateText("", undefined)).toBe("—");
  });

  it("is edited beside the work unit and saved as default_rate; blank clears it", async () => {
    const onSaved = vi.fn();
    wrap(<OperationsTable crop="Avocado" rows={OPS} canEdit canSeePay onSaved={onSaved} />);
    const row = screen.getByTestId("op-OP-1");
    const input = within(row).getByLabelText("Rate per unit") as HTMLInputElement;
    expect(input.value).toBe("12.5");
    fireEvent.change(input, { target: { value: "15" } });
    fireEvent.click(within(row).getByRole("button", { name: "Save Weeding" }));
    await waitFor(() => expect(saveOperation).toHaveBeenCalledWith(expect.objectContaining({ name: "OP-1", default_rate: 15 })));
    const scout = screen.getByTestId("op-OP-2");
    expect((within(scout).getByLabelText("Rate per unit") as HTMLInputElement).value).toBe("");
    fireEvent.change(input, { target: { value: "" } });
    fireEvent.click(within(row).getByRole("button", { name: "Save Weeding" }));
    await waitFor(() => expect(saveOperation).toHaveBeenLastCalledWith(expect.objectContaining({ default_rate: 0 })));
  });

  it("is shown read only, and not at all to viewers who may not see pay", () => {
    const { unmount } = wrap(<OperationsTable crop="Avocado" rows={OPS} canEdit={false} canSeePay onSaved={() => {}} />);
    expect(screen.getByText("KES 12.50 / Row")).toBeTruthy();
    unmount();
    wrap(<OperationsTable crop="Avocado" rows={OPS} canEdit canSeePay={false} onSaved={() => {}} />);
    expect(screen.queryByLabelText("Rate per unit")).toBeNull();
    expect(screen.queryByText(/Rate per unit/)).toBeNull();
  });
});

describe("labour term", () => {
  beforeEach(() => vi.mocked(saveLabourSettings).mockReset());

  it("asks what the farm calls its casual labourers and saves the word", async () => {
    vi.mocked(saveLabourSettings).mockResolvedValue({ term: { plural: "Value Adders", singular: "Value Adder" } } as never);
    const onSaved = vi.fn();
    wrap(<LabourTermForm term={{ plural: "Casual Labourers", singular: "Casual Labourer" }} canEdit onSaved={onSaved} />);
    const plural = screen.getByLabelText("What do you call your casual labourers?") as HTMLInputElement;
    expect(plural.value).toBe("Casual Labourers");
    fireEvent.change(plural, { target: { value: "Value Adders" } });
    // the old singular no longer fits: it is left for the server to work out
    expect((screen.getByLabelText("And one of them?") as HTMLInputElement).value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Save the word" }));
    await waitFor(() => expect(saveLabourSettings).toHaveBeenCalledWith({ labour_term: "Value Adders", labour_term_singular: "" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith({ plural: "Value Adders", singular: "Value Adder" }));
    expect(labourTerm()).toEqual({ plural: "Value Adders", singular: "Value Adder" });
  });

  it("keeps a typed singular and is read only without edit rights", async () => {
    vi.mocked(saveLabourSettings).mockResolvedValue({ term: { plural: "Staff", singular: "Staff member" } } as never);
    const { unmount } = wrap(<LabourTermForm term={{ plural: "Casual Labourers", singular: "Casual Labourer" }} canEdit />);
    fireEvent.change(screen.getByLabelText("What do you call your casual labourers?"), { target: { value: "Staff" } });
    fireEvent.change(screen.getByLabelText("And one of them?"), { target: { value: "Staff member" } });
    fireEvent.click(screen.getByRole("button", { name: "Save the word" }));
    await waitFor(() => expect(saveLabourSettings).toHaveBeenCalledWith({ labour_term: "Staff", labour_term_singular: "Staff member" }));
    unmount();
    wrap(<LabourTermForm term={{ plural: "Casual Labourers", singular: "Casual Labourer" }} canEdit={false} />);
    expect((screen.getByLabelText("What do you call your casual labourers?") as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Save the word" })).toBeNull();
  });
});
