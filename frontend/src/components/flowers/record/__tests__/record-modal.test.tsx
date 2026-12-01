import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/Toast";
import { parseOpen, withOpen } from "@/lib/open-record";
import { serverMessage, type RecordPayload } from "@/lib/record-api";
import { RecordHost } from "../RecordHost";
import { RecordLink } from "../RecordLink";

const f = (fieldname: string, fieldtype: string, label: string | null, extra: Record<string, unknown> = {}) => ({
  fieldname, fieldtype, label, options: null, reqd: 0, read_only: 0, hidden: 0, depends_on: null, mandatory_depends_on: null,
  read_only_depends_on: null, description: null, precision: null, in_list_view: 0, columns: 0, collapsible: 0, permlevel: 0, default: null, ...extra,
});

function protocol(doctype = "Crop Protocol"): RecordPayload {
  return {
    doctype,
    name: "110402-Carzan St",
    doc: {
      name: "110402-Carzan St", doctype, modified: "2026-11-05 09:05:05.716042", docstatus: 0,
      custom_sf_title: "110402-Carzan St", crop_type: "Summer Flowers", section: "Summer Flowers", farm: "Carzan Ks", variety: "110402", plants_per_sqm: 6.5,
      custom_is_summer_flower: 1, custom_sf_weeks_planting_to_first_cut: 20, custom_sf_grade_total_pct: 100,
      custom_sf_flush_schedule: [
        { name: "r1", doctype: "Summer Flower Protocol Flush", idx: 1, flush_number: 1, weeks_from_planting: 20, stems_per_plant: 2.7 },
        { name: "r2", doctype: "Summer Flower Protocol Flush", idx: 2, flush_number: 2, weeks_from_planting: 28, stems_per_plant: 2.1 },
      ],
      custom_sf_ways: [{ name: "w1", doctype: "Crop Protocol Way", idx: 1, route: "TC to motherstock", share_pct: 100 }],
      custom_sf_grade_allocation: [{ name: "g1", doctype: "Summer Flower Protocol Grade", idx: 1, grade: "80cm", allocation_pct: 100 }],
    },
    meta: {
      title_field: "custom_sf_title",
      is_submittable: 0,
      fields: [
        f("custom_sf_title", "Data", "Protocol", { read_only: 1 }),
        f("crop_type", "Select", "Crop Type", { reqd: 1, choices: ["", "Roses", "Summer Flowers"] }),
        f("farm", "Link", "Farm", { options: "Farm" }),
        f("section", "Link", "Section", { options: "Production Section", read_only: 1 }),
        f("variety", "Link", "Variety", { options: "Item", reqd: 1 }),
        f("plants_per_sqm", "Float", "Plant density (plants/sqm)"),
        f("custom_sf_tab_cycle", "Tab Break", "Growing Cycle"),
        f("custom_sf_flush_section", "Section Break", "Harvest shape"),
        f("custom_sf_weeks_planting_to_first_cut", "Int", "Weeks planting → first cut"),
        f("custom_sf_flush_schedule", "Table", "Flush Schedule", { options: "Summer Flower Protocol Flush" }),
        f("custom_sf_tab_prop", "Tab Break", "Plant and Materials Planning"),
        f("custom_sf_ways_section", "Section Break", "Routes"),
        f("custom_sf_routes_html", "HTML", "Routes"),
        f("custom_sf_ways", "Table", "Ways in", { options: "Crop Protocol Way", hidden: 1 }),
        f("custom_sf_tab_grades", "Tab Break", "Grades & Losses"),
        f("custom_sf_grade_allocation", "Table", "Grade Allocation", { options: "Summer Flower Protocol Grade" }),
        f("custom_sf_grade_total_pct", "Percent", "Total %", { read_only: 1 }),
        f("custom_sf_hidden_tab", "Tab Break", "Geometry", { hidden: 1 }),
        f("custom_sf_hidden_field", "Float", "Never shown", { hidden: 1 }),
      ],
      tables: {
        custom_sf_flush_schedule: {
          doctype: "Summer Flower Protocol Flush",
          fields: [f("flush_number", "Int", "Flush", { in_list_view: 1 }), f("weeks_from_planting", "Int", "Weeks from planting", { in_list_view: 1 }), f("stems_per_plant", "Float", "Stems per plant", { in_list_view: 1 })],
        },
        custom_sf_ways: { doctype: "Crop Protocol Way", fields: [f("route", "Data", "Route", { in_list_view: 1 }), f("share_pct", "Percent", "Share", { in_list_view: 1 })] },
        custom_sf_grade_allocation: {
          doctype: "Summer Flower Protocol Grade",
          fields: [f("grade", "Data", "Grade", { in_list_view: 1 }), f("allocation_pct", "Percent", "Allocation %", { in_list_view: 1 })],
        },
      },
    },
    titles: { "Item::110402": "Carzan St" },
    perms: { read: true, write: true, create: true, delete: false, submit: false, cancel: false },
    workflow: { name: "Crop Protocol Approval", state_field: "custom_sf_protocol_status", state: "Approved", transitions: [{ action: "Revise", next_state: "Draft" }] },
    operations: [
      { key: "calibrate", label: "Calibrate from Actuals", tone: "default", confirm: null, fields: [], about: "Reads the harvest history." },
      { key: "generate_budget", label: "Generate budget", tone: "default", confirm: null, fields: [], about: null },
      { key: "end_cycle", label: "Record uprooting", tone: "default", confirm: null, fields: [], about: null },
    ],
    related: {
      versions: [{ name: "110402-Carzan St-v1", version: 1, version_status: "Active", is_current: 1, effective_from: "2026-11-01" }],
      cycles: { count: 3, by_status: { Active: 2, Ended: 1 }, rows: [{ name: "CC-1", status: "Active" }] },
    },
  };
}

type Call = { url: string; body: Record<string, unknown> };
let calls: Call[];
let responder: (url: string, body: Record<string, unknown>) => { status?: number; body: unknown };

function stubFetch() {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: { body?: string }) => {
      const body = init?.body ? (JSON.parse(init.body) as Record<string, unknown>) : {};
      calls.push({ url, body });
      const r = responder(url, body);
      const status = r.status ?? 200;
      return { ok: status < 400, status, statusText: "ERR", text: async () => JSON.stringify(r.body) };
    }),
  );
}

const ok = (message: unknown) => ({ body: { message } });
function defaultResponder(url: string, body: Record<string, unknown> = {}) {
  if (url.endsWith("api.record.record")) return ok(protocol(String(body.doctype ?? "Crop Protocol")));
  if (url.endsWith("protocol_recompute_diff")) return ok({ name: "110402-Carzan St", changes: [{ fieldname: "total_flushes", label: "Lifetime flushes", stored: 7, computed: 8 }], error: null });
  if (url.endsWith("frappe.client.save")) return ok({ ...protocol().doc, plants_per_sqm: 7 });
  return ok(null);
}

const mount = () => render(<ToastProvider><RecordHost /></ToastProvider>);
const openHash = (h: string) => {
  window.history.replaceState(null, "", h);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
};

// The modal is a lazy chunk: warm it so the first test is not racing the transform.
beforeAll(async () => {
  await import("../RecordModal");
}, 30000);

beforeEach(() => {
  responder = defaultResponder;
  stubFetch();
  openHash("#/summer-flowers/protocols");
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("open-record hash helpers", () => {
  it("reads and writes ?open= and keeps the Farm / Block filter", () => {
    const h = withOpen("#/summer-flowers/cycles?farm=Bondet", { doctype: "Crop Protocol", name: "110402-Carzan St" });
    expect(h).toContain("farm=Bondet");
    expect(parseOpen(h)).toEqual({ doctype: "Crop Protocol", name: "110402-Carzan St" });
    expect(withOpen(h, null)).toBe("#/summer-flowers/cycles?farm=Bondet");
    expect(parseOpen("#/a/b")).toBeNull();
  });
  it("keeps a slash inside the name", () => {
    const h = withOpen("#/c/v", { doctype: "Block", name: "A/B" });
    expect(parseOpen(h)).toEqual({ doctype: "Block", name: "A/B" });
  });
  it("prefers the server's own words in a refusal", () => {
    const msg = serverMessage({ _server_messages: JSON.stringify([JSON.stringify({ message: "<b>Grade total</b> must be 100%" })]), exception: "frappe.exceptions.ValidationError: x" }, "fallback");
    expect(msg).toBe("Grade total must be 100%");
  });
});

describe("RecordModal", () => {
  it("opens a Crop Protocol as a short Details view with a link to Crop Material Planning, none of the planning tabs", async () => {
    openHash("#/summer-flowers/protocols?open=Crop%20Protocol%2F110402-Carzan%20St");
    mount();
    const modal = await screen.findByTestId("record-modal");
    const summary = await within(modal).findByTestId("record-summary");
    expect(within(modal).getByRole("heading", { name: "110402-Carzan St" })).toBeInTheDocument();
    expect(within(summary).getByText("Carzan Ks")).toBeInTheDocument();
    expect(within(summary).getByText("Carzan St")).toBeInTheDocument(); // variety by its item name
    expect(within(summary).getByText("Summer Flowers")).toBeInTheDocument(); // its Production Section
    for (const t of ["Growing Cycle", "Plant and Materials Planning", "Grades & Losses", "Versions & Cycles", "Details"]) {
      expect(within(modal).queryByRole("tab", { name: t })).toBeNull();
    }
    expect(within(modal).queryByTestId("protocol-stale")).toBeNull();
    expect(within(modal).queryByTestId("table-custom_sf_flush_schedule")).toBeNull();
    expect(within(modal).queryByRole("button", { name: /Edit|Recalculate|Calibrate|Revise/ })).toBeNull();
    const link = within(modal).getByRole("link", { name: /Open in Crop Material Planning/ });
    expect(link.getAttribute("href")).toBe("/planning_app#/summer-flowers/protocols?open=Crop%20Protocol/110402-Carzan%20St");
    expect(calls.some((c) => c.url.includes("recompute") || c.url.endsWith("crop_protocol.recalculate"))).toBe(false);
  });

  it("keeps the form's tabs and a child table for the other records, without hidden fields", async () => {
    openHash("#/summer-flowers/protocols?open=Production%20Plan%20Form%2F110402-Carzan%20St");
    mount();
    const modal = await screen.findByTestId("record-modal");
    await within(modal).findByText("Approved"); // workflow state badge
    for (const t of ["Details", "Growing Cycle", "Grades & Losses", "Related"]) {
      expect(within(modal).getByRole("tab", { name: t })).toBeInTheDocument();
    }
    expect(within(modal).queryByRole("tab", { name: "Geometry" })).toBeNull();
    expect(within(modal).queryByText("Never shown")).toBeNull();
    fireEvent.mouseDown(within(modal).getByRole("tab", { name: "Growing Cycle" }), { button: 0 });
    fireEvent.click(within(modal).getByRole("tab", { name: "Growing Cycle" }));
    const tbl = await screen.findByTestId("table-custom_sf_flush_schedule");
    expect(within(tbl).getAllByRole("row")).toHaveLength(3);
  });

  it("offers the workflow action and the operations, without Calibrate or Generate Budget, and runs the transition through apply_workflow", async () => {
    openHash("#/summer-flowers/protocols?open=Production%20Plan%20Form%2F110402-Carzan%20St");
    mount();
    const modal = await screen.findByTestId("record-modal");
    const actions = await within(modal).findByTestId("record-actions");
    expect(within(actions).getByRole("button", { name: "Record uprooting" })).toBeInTheDocument();
    expect(within(actions).queryByRole("button", { name: "Calibrate from Actuals" })).toBeNull();
    expect(within(actions).queryByRole("button", { name: "Generate budget" })).toBeNull();
    fireEvent.click(within(actions).getByRole("button", { name: "Revise" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("apply_workflow"))).toBe(true));
    const c = calls.find((x) => x.url.endsWith("apply_workflow"))!;
    expect(c.body.action).toBe("Revise");
    expect(JSON.parse(String(c.body.doc))).toEqual({ doctype: "Production Plan Form", name: "110402-Carzan St" });
  });

  it("edits a field and saves the whole document, modified included, through frappe.client.save", async () => {
    openHash("#/summer-flowers/protocols?open=Production%20Plan%20Form%2F110402-Carzan%20St");
    mount();
    const modal = await screen.findByTestId("record-modal");
    fireEvent.click(await within(modal).findByRole("button", { name: /Edit/ }));
    const input = within(modal).getByLabelText("Plant density (plants/sqm)");
    fireEvent.change(input, { target: { value: "7" } });
    fireEvent.click(within(modal).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("frappe.client.save"))).toBe(true));
    const sent = JSON.parse(String(calls.find((c) => c.url.endsWith("frappe.client.save"))!.body.doc));
    expect(sent.plants_per_sqm).toBe(7);
    expect(sent.modified).toBe("2026-11-05 09:05:05.716042");
    expect(sent.custom_sf_flush_schedule).toHaveLength(2);
    expect(await screen.findByText("Saved 110402-Carzan St.")).toBeInTheDocument();
  });

  it("shows the server's validation message in a toast and stays in edit mode", async () => {
    responder = (url) =>
      url.endsWith("frappe.client.save")
        ? { status: 417, body: { exc_type: "ValidationError", _server_messages: JSON.stringify([JSON.stringify({ message: "Grade allocation must add up to 100%" })]) } }
        : defaultResponder(url);
    openHash("#/summer-flowers/protocols?open=Production%20Plan%20Form%2F110402-Carzan%20St");
    mount();
    const modal = await screen.findByTestId("record-modal");
    fireEvent.click(await within(modal).findByRole("button", { name: /Edit/ }));
    fireEvent.change(within(modal).getByLabelText("Plant density (plants/sqm)"), { target: { value: "9" } });
    fireEvent.click(within(modal).getByRole("button", { name: "Save" }));
    // Radix hides everything outside the dialog from the accessibility tree, the toast included.
    const alert = await screen.findByRole("alert", { hidden: true });
    expect(alert).toHaveTextContent("Grade allocation must add up to 100%");
    expect(within(modal).getByRole("button", { name: "Save" })).toBeInTheDocument();
  });

  it("closes on the back button", async () => {
    mount();
    expect(screen.queryByTestId("record-modal")).toBeNull();
    render(<RecordLink doctype="Crop Protocol" name="110402-Carzan St">open it</RecordLink>);
    fireEvent.click(screen.getByText("open it"));
    expect(window.location.hash).toContain("open=Crop+Protocol%2F110402-Carzan+St");
    await screen.findByTestId("record-modal");
    act(() => window.history.back());
    await waitFor(() => expect(screen.queryByTestId("record-modal")).toBeNull());
    expect(window.location.hash).not.toContain("open=");
  });
});
