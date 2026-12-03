import { BUILTIN_MODE, type LabourModeStatus } from "@/lib/labourpay-api";

const POINTER = "Labour is recorded in Work Management (and its app).";
const ADVICE = "Work Management is installed — connect it so labour runs there.";

/** The labour connection as the server describes it, for the three states. */
export function labourMode(state: "absent" | "advice" | "connected", over: Partial<LabourModeStatus> = {}): LabourModeStatus {
  if (state === "absent") return { ...BUILTIN_MODE, can_manage: true, ...over };
  if (state === "advice")
    return { ...BUILTIN_MODE, wm_installed: true, wm_inbound: true, can_connect: true, advice: true, advice_message: ADVICE, can_manage: true, ...over };
  return {
    ...BUILTIN_MODE,
    mode: "Work Management",
    wm_installed: true,
    wm_inbound: true,
    connected: true,
    labour_in_work_management: true,
    message: POINTER,
    connected_on: "2026-12-01 09:00:00",
    connected_by: "manager@example.com",
    can_manage: true,
    ...over,
  };
}
