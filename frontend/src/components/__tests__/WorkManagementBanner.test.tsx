import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderPage } from "@/pages/__tests__/helpers";
import { labourMode } from "@/pages/__tests__/wm-fixtures";

vi.mock("@/lib/labourpay-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/labourpay-api")>()),
  connectWorkManagement: vi.fn(),
}));
import * as pay from "@/lib/labourpay-api";
import { WorkManagementBanner } from "@/components/WorkManagementBanner";

beforeEach(() => {
  vi.mocked(pay.connectWorkManagement).mockReset();
});

describe("WorkManagementBanner", () => {
  it("renders nothing when Work Management is not installed", () => {
    renderPage(<WorkManagementBanner status={labourMode("absent")} />);
    expect(screen.queryByTestId("wm-banner")).toBeNull();
  });

  it("renders nothing before the state is known", () => {
    renderPage(<WorkManagementBanner status={null} />);
    expect(screen.queryByTestId("wm-banner")).toBeNull();
  });

  it("advises connecting, with Connect for a manager", () => {
    renderPage(<WorkManagementBanner status={labourMode("advice")} />);
    expect(screen.getByText("Work Management is installed — connect it so labour runs there.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Connect" })).toBeInTheDocument();
  });

  it("advises without Connect for someone who is not a manager", () => {
    renderPage(<WorkManagementBanner status={labourMode("advice", { can_manage: false })} />);
    expect(screen.getByText(/connect it so labour runs there/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect" })).toBeNull();
  });

  it("offers no Connect while Work Management cannot receive tasks", () => {
    const msg = "Work Management is installed but this version cannot receive production's tasks yet.";
    renderPage(<WorkManagementBanner status={labourMode("advice", { can_connect: false, wm_inbound: false, advice_message: msg })} />);
    expect(screen.getByText(msg)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect" })).toBeNull();
  });

  it("connects and shows the setup gaps", async () => {
    vi.mocked(pay.connectWorkManagement).mockResolvedValue({
      ...labourMode("connected"),
      farms_mapped: [],
      farms_unmapped: ["Mutara"],
      units_without_warehouse: [{ unit: "U1", unit_name: "Block 1", farm: "Mutara" }],
      operations_without_task: [{ name: "OP1", operation_name: "Pruning", crop: "Avocado" }],
    });
    const onChange = vi.fn();
    renderPage(<WorkManagementBanner status={labourMode("advice")} onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: "Connect" }));
    await waitFor(() => expect(onChange).toHaveBeenCalled());
    expect(onChange.mock.calls[0][0]).toMatchObject({ connected: true });
  });

  it("keeps the connected state and gaps when no parent takes it", async () => {
    vi.mocked(pay.connectWorkManagement).mockResolvedValue({
      ...labourMode("connected"),
      farms_unmapped: ["Mutara"],
      units_without_warehouse: [],
      operations_without_task: [{ name: "OP1", operation_name: "Pruning", crop: "Avocado" }],
    });
    renderPage(<WorkManagementBanner status={labourMode("advice")} />);
    fireEvent.click(screen.getByRole("button", { name: "Connect" }));
    expect(await screen.findByText("Labour is recorded in Work Management (and its app).")).toBeInTheDocument();
    const gaps = screen.getByTestId("wm-gaps");
    expect(gaps).toHaveTextContent("Farms without a Work Management project (1): Mutara");
    expect(gaps).toHaveTextContent("Operations without a Work Management activity (1): Pruning (Avocado)");
    expect(gaps).not.toHaveTextContent("Units without a warehouse");
  });

  it("points to Work Management when connected", () => {
    renderPage(<WorkManagementBanner status={labourMode("connected")} />);
    expect(screen.getByText("Labour is recorded in Work Management (and its app).")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect" })).toBeNull();
  });
});
