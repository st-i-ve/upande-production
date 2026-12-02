import { afterEach, describe, expect, it } from "vitest";
import { labourLabel, labourTerm, labourWords, setLabourTerm } from "../labour-term";
import { viewLabel } from "../crops";

describe("labour term (Upande Production Settings > Labour Term)", () => {
  afterEach(() => setLabourTerm(null));

  it("defaults to Casual Labourers", () => {
    expect(labourTerm()).toEqual({ plural: "Casual Labourers", singular: "Casual Labourer" });
    expect(viewLabel("casual-labourers")).toBe("Casual Labourers");
  });

  it("follows the farm's choice everywhere", () => {
    setLabourTerm({ plural: "Value Adders", singular: "Value Adder" });
    expect(viewLabel("casual-labourers")).toBe("Value Adders");
    expect(labourWords()).toEqual({ plural: "value adders", singular: "value adder" });
    expect(labourLabel()).toEqual({ plural: "Value adders", singular: "Value adder" });
  });

  it("falls back to the default when the bootstrap sends nothing", () => {
    setLabourTerm({ plural: "Value Adders", singular: "Value Adder" });
    setLabourTerm(undefined);
    expect(labourTerm().plural).toBe("Casual Labourers");
  });
});
