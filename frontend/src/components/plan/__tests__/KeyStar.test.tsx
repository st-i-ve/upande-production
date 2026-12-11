import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { KeyStar, PastPlannedBadge } from "@/components/plan/badges";

describe("KeyStar", () => {
  it("draws a filled, labelled inline SVG star in the theme's gold", () => {
    render(<KeyStar />);
    const star = screen.getByRole("img", { name: "Key activity" });
    expect(star.tagName.toLowerCase()).toBe("svg");
    expect(star.getAttribute("width")).toBe("14");
    expect(star.querySelector("title")?.textContent).toBe("Key activity");
    expect(star.querySelector("path")?.getAttribute("fill")).toBe("currentColor");
    expect(star.getAttribute("class")).toMatch(/--sd-target/);
  });

  it("takes a size", () => {
    render(<KeyStar size={18} />);
    expect(screen.getByRole("img", { name: "Key activity" }).getAttribute("height")).toBe("18");
  });
});

describe("PastPlannedBadge", () => {
  it("reads Past planned date", () => {
    render(<PastPlannedBadge />);
    expect(screen.getByTestId("past-planned").textContent).toBe("Past planned date");
  });
});
