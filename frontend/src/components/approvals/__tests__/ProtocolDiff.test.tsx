import "@testing-library/jest-dom/vitest";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ProtocolDiff } from "@/components/approvals/ProtocolDiff";

describe("ProtocolDiff", () => {
  it("shows a change to Times per week", () => {
    render(
      <ProtocolDiff
        diff={{
          name: "S v2", previous: "S", fields: [],
          steps: [{ table: "cultural_activities", change: "changed", operation: "OP", operation_name: "Irrigation",
            changes: [{ field: "times_per_week", before: 1, after: 3 }] }],
        }}
      />,
    );
    expect(screen.getByText(/Times per week/)).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();
  });

  it("says ×N / week on an added cultural row", () => {
    render(
      <ProtocolDiff
        diff={{
          name: "S", previous: null, fields: [],
          steps: [{ table: "cultural_activities", change: "added", operation: "OP", operation_name: "Irrigation",
            after: { operation: "OP", schedule: "Interval", interval_weeks: 1, times_per_week: 3, establishment_period_weeks: 0, pre_harvest_interval_days: 0, planned_qty: null, description: null } }],
        }}
      />,
    );
    expect(screen.getByText(/3× \/ week/)).toBeInTheDocument();
  });

  it("names later-cycle timing and pre-planting weeks", () => {
    render(
      <ProtocolDiff
        diff={{
          name: "S", previous: null, fields: [],
          steps: [
            { table: "key_activities", change: "added", operation: "H", operation_name: "Harvest",
              after: { operation: "H", week: 22, later_cycle_week: 20, repeats: "Every cycle", planned_qty: null, description: null } },
            { table: "key_activities", change: "added", operation: "B", operation_name: "Bed making",
              after: { operation: "B", week: -2, later_cycle_week: 0, repeats: "First cycle only", planned_qty: null, description: null } },
            { table: "cultural_activities", change: "added", operation: "S", operation_name: "Spray",
              after: { operation: "S", schedule: "Interval", interval_weeks: 1, establishment_period_weeks: 3, pre_harvest_interval_days: 0,
                later_cycle_timing: 1, later_cycle_establishment_weeks: 0, later_cycle_occurrences: 4, planned_qty: null, description: null } },
          ],
        }}
      />,
    );
    expect(screen.getByText("week 22, week 20 in later cycles")).toBeInTheDocument();
    expect(screen.getByText("week -2 (before planting), first cycle only")).toBeInTheDocument();
    expect(screen.getByText(/later cycles: from the cutback, 4 times/)).toBeInTheDocument();
  });

  it("labels a changed later-cycle week", () => {
    render(
      <ProtocolDiff
        diff={{
          name: "S v2", previous: "S", fields: [],
          steps: [{ table: "key_activities", change: "changed", operation: "H", operation_name: "Harvest",
            changes: [{ field: "later_cycle_week", before: 0, after: 20 }] }],
        }}
      />,
    );
    expect(screen.getByText(/Week in later cycles/)).toBeInTheDocument();
  });
});
