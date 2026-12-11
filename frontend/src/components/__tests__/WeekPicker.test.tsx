import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { KeyEvent } from "@/lib/key-events-api";

const call = vi.fn();
vi.mock("@/lib/frappe", async (orig) => ({ ...(await orig<typeof import("@/lib/frappe")>()), call: (...a: unknown[]) => call(...a) }));

import { IsoWeekPicker } from "@/components/WeekPicker";
import { clearKeyEventCache, marksByDay } from "@/lib/key-events-api";

const ev = (date: string, status: KeyEvent["status"], extra: Partial<KeyEvent> = {}): KeyEvent => ({
  cycle: "CY-1", unit: "Block A", cycle_no: 1, week: 6, operation: "OP-1", operation_name: "Pinch", date, kind: "key", status, ...extra,
});

const EVENTS: KeyEvent[] = [
  ev("2026-12-08", "assumed", { unit: "Block B", operation_name: "Disbud" }),
  ev("2026-12-08", "actual"),
  ev("2026-12-15", "assumed"),
  ev("2026-12-22", "proposed", { kind: "cutback", operation_name: "Cutback", projected: true, from_cycle: "CY-1", cycle: null }),
];

const W50 = { year: 2026, week: 50 }; // Mon 7 Dec 2026

beforeEach(() => {
  clearKeyEventCache();
  call.mockReset();
  call.mockResolvedValue({ events: EVENTS });
});

describe("IsoWeekPicker stepper", () => {
  it("moves one week back and forward, by button and by arrow key", () => {
    const onChange = vi.fn();
    render(<IsoWeekPicker value={W50} onChange={onChange} stepper />);
    fireEvent.click(screen.getByRole("button", { name: "Next week" }));
    expect(onChange).toHaveBeenLastCalledWith({ year: 2026, week: 51 });
    fireEvent.click(screen.getByRole("button", { name: "Previous week" }));
    expect(onChange).toHaveBeenLastCalledWith({ year: 2026, week: 49 });
    fireEvent.keyDown(screen.getByRole("button", { name: "Next week" }), { key: "ArrowLeft" });
    expect(onChange).toHaveBeenLastCalledWith({ year: 2026, week: 49 });
    expect(call).not.toHaveBeenCalled(); // no key events asked for
  });

  it("crosses the year end", () => {
    const onChange = vi.fn();
    render(<IsoWeekPicker value={{ year: 2026, week: 53 }} onChange={onChange} stepper />);
    fireEvent.click(screen.getByRole("button", { name: "Next week" }));
    expect(onChange).toHaveBeenLastCalledWith({ year: 2027, week: 1 });
  });
});

describe("IsoWeekPicker key-event marks", () => {
  it("colours the days by the most relevant status, counts them, and shows the legend", async () => {
    render(<IsoWeekPicker value={W50} onChange={() => {}} keyEvents={{ crop: "Roses", farm: "Farm 1" }} />);
    await waitFor(() => expect(call).toHaveBeenCalled());
    expect(call.mock.calls[0][0]).toBe("upande_production.api.production.cycle_key_events");
    expect(call.mock.calls[0][1]).toMatchObject({ crop: "Roses", farm: "Farm 1", frm: "2026-11-24", to: "2027-01-07" });

    fireEvent.click(screen.getByRole("button", { name: "Week" }));
    await waitFor(() => expect(document.querySelector('[data-key-status="actual"]')).not.toBeNull());

    const eighth = document.querySelector('[data-key-status="actual"]')!;
    expect(eighth.closest("td")).toHaveClass("key-day", "key-day-actual");
    expect(eighth).toHaveAttribute("title", expect.stringContaining("Block A · Pinch · Week 6"));
    expect(eighth).toHaveAttribute("title", expect.stringContaining("Block B · Disbud · Week 6"));
    expect(eighth.querySelector('[data-testid="key-day-count"]')).toHaveTextContent("2");

    expect(document.querySelector('[data-key-status="assumed"]')!.closest("td")).toHaveClass("key-day-assumed");
    const proposed = document.querySelector('[data-key-status="proposed"]')!;
    expect(proposed.closest("td")).toHaveClass("key-day-proposed");
    expect(proposed).toHaveAttribute("title", "Block A · Cutback · Week 6 · next cycle");

    expect(screen.getByTestId("key-event-legend")).toBeInTheDocument();
    expect(screen.getByTestId("key-legend-actual")).toHaveTextContent("Cycle started");
    expect(screen.getByTestId("key-legend-assumed")).toBeInTheDocument();
    expect(screen.getByTestId("key-legend-proposed")).toBeInTheDocument();
  });

  it("marks nothing when the call fails", async () => {
    call.mockResolvedValue({ error: "Not permitted" });
    render(<IsoWeekPicker value={W50} onChange={() => {}} keyEvents={{ crop: "Roses", farm: "Farm 1" }} />);
    await waitFor(() => expect(call).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "Week" }));
    await screen.findByTestId("key-event-legend");
    expect(document.querySelector("[data-key-status]")).toBeNull();
  });
});

describe("marksByDay", () => {
  it("prefers actual over proposed over assumed", () => {
    const m = marksByDay([ev("2026-01-05", "assumed"), ev("2026-01-05", "proposed"), ev("2026-01-06", "assumed"), ev("2026-01-06", "actual")]);
    expect(m.get("2026-01-05")).toMatchObject({ status: "proposed", count: 2 });
    expect(m.get("2026-01-06")).toMatchObject({ status: "actual", count: 2 });
  });
});
