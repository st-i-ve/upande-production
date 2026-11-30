import { describe, expect, it } from "vitest";
import { parseRoute, routeHash } from "@/lib/router";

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
  it("round-trips with routeHash", () => {
    expect(parseRoute(routeHash("onion", "costs"))).toEqual({ crop: "onion", view: "costs" });
  });
});
