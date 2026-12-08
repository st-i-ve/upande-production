import { describe, expect, it } from "vitest";
import { operationsFor, type OperationOption } from "@/components/plan/AddTaskDialog";

const op = (name: string, field_crops?: string[]): OperationOption => ({ name, operation_name: name, work_uom: null, field_crops });
const ops = [op("Weeding"), op("Napier trimming", ["Napier"]), op("Fruit picking", ["Avocado", "Mango"]), op("Old", [])];

describe("operationsFor", () => {
  it("keeps open operations and the ones kept for the unit's crop", () => {
    expect(operationsFor(ops, ["Avocado"]).map((o) => o.name)).toEqual(["Weeding", "Fruit picking", "Old"]);
    expect(operationsFor(ops, ["Napier"]).map((o) => o.name)).toEqual(["Weeding", "Napier trimming", "Old"]);
  });

  it("a unit growing two crops gets the operations of either", () => {
    expect(operationsFor(ops, ["Napier", "Mango"]).map((o) => o.name)).toEqual(ops.map((o) => o.name));
  });

  it("a unit with no known crop gets everything", () => {
    expect(operationsFor(ops, [])).toBe(ops);
  });
});
