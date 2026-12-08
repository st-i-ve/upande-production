import { describe, expect, it } from "vitest";
import { carriedQuery, LEGACY_VIEWS, parseRoute, routeHash, VIEWS } from "@/lib/router";

describe("parseRoute", () => {
  it("reads crop and view", () => {
    expect(parseRoute("#/fruits-vegetables/plan")).toEqual({
      crop: "fruits-vegetables",
      view: "plan",
    });
  });
  it("defaults an empty hash", () => {
    expect(parseRoute("")).toEqual({ crop: null, view: "overview" });
  });
  it("defaults the view when only a crop is given or the view is unknown", () => {
    expect(parseRoute("#/avocado")).toEqual({ crop: "avocado", view: "overview" });
    expect(parseRoute("#/avocado/nonsense")).toEqual({ crop: "avocado", view: "overview" });
  });
  it("reads hyphenated views and ignores a query string", () => {
    expect(parseRoute("#/onion/casual-labourers?x=1")).toEqual({ crop: "onion", view: "casual-labourers" });
  });
  it("reads the labour pay views", () => {
    expect(parseRoute("#/avocado/attendance").view).toBe("attendance");
    expect(parseRoute("#/avocado/pay-runs").view).toBe("overview");
  });
  it("maps the retired value-adders route to casual-labourers", () => {
    expect(parseRoute("#/avocado/value-adders")).toEqual({ crop: "avocado", view: "casual-labourers" });
  });
  it("maps the layout-specific and land-word routes to the shared, function-named views", () => {
    expect(parseRoute("#/g/blocks").view).toBe("units");
    expect(parseRoute("#/g/greenhouses").view).toBe("units");
    expect(parseRoute("#/g/flower-overview").view).toBe("overview");
    expect(parseRoute("#/g/flower-cycles?q=V1").view).toBe("cycles");
    expect(parseRoute("#/g/plan-form").view).toBe("plan");
  });
  it("every legacy route lands on a known view", () => {
    for (const v of Object.values(LEGACY_VIEWS)) expect(VIEWS).toContain(v);
    for (const k of Object.keys(LEGACY_VIEWS)) expect(VIEWS).not.toContain(k);
  });
  it("round-trips with routeHash", () => {
    expect(parseRoute(routeHash("onion", "costs"))).toEqual({ crop: "onion", view: "costs" });
  });
  it("reads the setup view", () => {
    expect(parseRoute("#/test-section-a/setup")).toEqual({ crop: "test-section-a", view: "setup" });
  });
});

describe("carriedQuery", () => {
  it("carries the farm/block filter and the crop scope within a section", () => {
    expect(carriedQuery("s-a", undefined, "#/s-a/plan?farm=F1&fc=Crop%20X&other=1")).toBe("farm=F1&fc=Crop+X");
  });
  it("drops them on a section switch", () => {
    expect(carriedQuery("s-b", undefined, "#/s-a/plan?farm=F1&fc=Crop+X")).toBe("");
  });
  it("puts in or takes out an explicit scope", () => {
    expect(carriedQuery("s-a", { scope: "Crop Y" }, "#/s-a/plan?fc=Crop+X")).toBe("fc=Crop+Y");
    expect(carriedQuery("s-a", { scope: null }, "#/s-a/plan?farm=F1&fc=Crop+X")).toBe("farm=F1");
    expect(carriedQuery("s-b", { scope: "Crop Y" }, "#/s-a/plan?farm=F1")).toBe("fc=Crop+Y");
  });
});
