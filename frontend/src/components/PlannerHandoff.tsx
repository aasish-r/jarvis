import { createContext, useCallback, useContext, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

/** What the board hands to the Planner: its day and TODAY's manual order. */
export interface PlannerHandoffRequest {
  date: string;
  taskIds: string[];
}

type OpenPlannerHandoff = (request: PlannerHandoffRequest) => void;

/**
 * The route context seam for the board → Planner handoff.
 *
 * "Put today on the calendar" navigates straight to the existing Planner with
 * the board's ordered task ids in route state; the Planner asks the server for
 * one deterministic suggested plan with them, shows greyed ghost blocks, and
 * books nothing until the user accepts. There is no handoff modal.
 */
const PlannerHandoffContext = createContext<OpenPlannerHandoff | null>(null);

export function PlannerHandoffProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const openPlannerHandoff = useCallback<OpenPlannerHandoff>(
    (request) => {
      navigate("/planner?from=board", {
        state: { taskIds: request.taskIds, date: request.date },
      });
    },
    [navigate],
  );

  return (
    <PlannerHandoffContext.Provider value={openPlannerHandoff}>
      {children}
    </PlannerHandoffContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function usePlannerHandoff(): OpenPlannerHandoff | null {
  return useContext(PlannerHandoffContext);
}
