import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { blockOptions, filterQuery, parseFilter, useFarmBlockFilter, withFilter } from "@/lib/use-farm-block-filter";
import { routeHash } from "@/lib/router";

describe("farm/block filter in the hash query", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", "#/summer-flowers/cycles");
  });

  it("parses and writes the query, keeping the route", () => {
    expect(parseFilter("#/summer-flowers/cycles?farm=Bondet&block=Bondet%20-%20Block%201")).toEqual({ farm: "Bondet", block: "Bondet - Block 1" });
    expect(parseFilter("#/summer-flowers/cycles")).toEqual({ farm: "", block: "" });
    expect(withFilter("#/summer-flowers/cycles", { farm: "A B" })).toBe("#/summer-flowers/cycles?farm=A+B");
    expect(withFilter("#/x/y?farm=A&block=B", { block: "" })).toBe("#/x/y?farm=A");
    expect(withFilter("#/x/y?farm=A", { farm: "" })).toBe("#/x/y");
    expect(filterQuery("#/x/y?farm=A&other=1")).toBe("farm=A");
    // the crop scope rides along with the filter
    expect(filterQuery("#/x/y?fc=Crop%20X&farm=A&other=1")).toBe("farm=A&fc=Crop+X");
    expect(routeHash("c", "cycles", "farm=A")).toBe("#/c/cycles?farm=A");
  });

  it("sets the farm, then a block; a new farm drops the block; clear resets; the hash follows", () => {
    const { result } = renderHook(() => useFarmBlockFilter());
    expect(result.current.active).toBe(false);
    act(() => result.current.setFarm("Bondet"));
    expect(result.current.farm).toBe("Bondet");
    expect(window.location.hash).toBe("#/summer-flowers/cycles?farm=Bondet");
    act(() => result.current.setBlock("Bondet - Block 1"));
    expect(result.current.block).toBe("Bondet - Block 1");
    act(() => result.current.setFarm("Kariki Thika"));
    expect(result.current.block).toBe("");
    expect(result.current.active).toBe(true);
    act(() => result.current.clear());
    expect(result.current.active).toBe(false);
    expect(window.location.hash).toBe("#/summer-flowers/cycles");
  });

  it("reads the filter already in the URL (refresh) and two hooks stay in step", () => {
    window.history.replaceState(null, "", "#/summer-flowers/protocols?farm=Bondet");
    const a = renderHook(() => useFarmBlockFilter());
    const b = renderHook(() => useFarmBlockFilter());
    expect(a.result.current.farm).toBe("Bondet");
    act(() => b.result.current.clear());
    expect(a.result.current.farm).toBe("");
  });

  it("narrows block options to the farm", () => {
    const opts = {
      mode: "block" as const,
      farms: [
        { farm: "A", blocks: [{ name: "A - B1", label: "B1", beds: 1, cycles: 1 }] },
        { farm: "B", blocks: [{ name: "B - B2", label: "B2", beds: 1, cycles: 0 }] },
      ],
    };
    expect(blockOptions(opts, "")).toEqual([{ value: "A - B1", label: "A · B1" }, { value: "B - B2", label: "B · B2" }]);
    expect(blockOptions(opts, "B")).toEqual([{ value: "B - B2", label: "B2" }]);
    expect(blockOptions(null, "B")).toEqual([]);
  });
});
