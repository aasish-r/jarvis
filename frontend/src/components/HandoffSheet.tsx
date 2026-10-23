import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import type { ViewReference } from "../types/conversation";
import { Button, Input, LoadingText, Modal, Text } from "../ui";
import { useViewActions } from "../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../viewComponents/ViewComponentHost";

/** What the board hands to the planner: its day and TODAY's manual order. */
export interface HandoffRequest {
  date: string;
  taskIds: string[];
}

interface HandoffQuestion {
  id?: string;
  prompt: string;
  choices?: { id: string; label: string }[];
}

interface HandoffLauncher {
  openHandoff(request: HandoffRequest): void;
}

const HandoffLauncherContext = createContext<HandoffLauncher | null>(null);

/**
 * The route context seam: the shell owns the sheet and the canvas focus, the
 * board only asks to open it. No global store; the callback comes from AppShell.
 */
export function HandoffLauncherProvider({
  onOpen,
  children,
}: {
  onOpen(request: HandoffRequest): void;
  children: ReactNode;
}) {
  const value = useMemo(() => ({ openHandoff: onOpen }), [onOpen]);
  return (
    <HandoffLauncherContext.Provider value={value}>
      {children}
    </HandoffLauncherContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useHandoffLauncher(): HandoffLauncher | null {
  return useContext(HandoffLauncherContext);
}

/**
 * The planner handoff sheet (#223): `planner.plan_day` with TODAY's ordered
 * task ids, rendered in the existing `planner.dayPlan` View Component. Nothing
 * is booked until the user confirms; a tradeoff question round-trips through
 * one answer field. Cancelling writes nothing.
 */
export function HandoffSheet({
  request,
  onCancel,
  onConfirm,
}: {
  request: HandoffRequest | null;
  onCancel(): void;
  onConfirm(): void;
}) {
  const viewActions = useViewActions();
  const [view, setView] = useState<ViewReference | null>(null);
  const [question, setQuestion] = useState<HandoffQuestion | null>(null);
  const [answer, setAnswer] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  // The trust spine's identity changes with the Conversation; keep the latest
  // in a ref so the one-shot plan request does not re-fire on a re-render.
  const actionsRef = useRef(viewActions);
  useEffect(() => {
    actionsRef.current = viewActions;
  }, [viewActions]);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const invokePlan = useCallback(
    async (planningAnswer?: string) => {
      if (!request) return;
      const actions = actionsRef.current;
      if (!actions) return;
      setLoading(true);
      setError(null);
      try {
        const result = await actions.invokeAction(
          "tasks.whiteboard",
          "plan_day",
          {
            date: request.date,
            task_ids: request.taskIds,
            ...(planningAnswer ? { planning_answer: planningAnswer } : {}),
          },
        );
        if (!alive.current) return;
        const planView =
          result.views?.find(
            (candidate) => candidate.component_id === "planner.dayPlan",
          ) ?? null;
        const nextQuestion =
          (result.output?.question as HandoffQuestion | undefined) ?? null;
        setView(planView);
        setQuestion(nextQuestion);
        if (!planView && !nextQuestion) {
          setError("The planner didn't return a plan.");
        }
      } catch {
        if (alive.current) {
          setError("The planner couldn't build a plan just now.");
        }
      } finally {
        if (alive.current) setLoading(false);
      }
    },
    [request],
  );

  useEffect(() => {
    if (!request) return;
    let cancelled = false;
    // Let the sheet render (and StrictMode double-invoke settle) before the
    // one read runs.
    const timer = window.setTimeout(() => {
      if (!cancelled) void invokePlan();
    }, 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request]);

  if (!request) return null;

  return (
    <Modal
      open
      onClose={onCancel}
      title="Put today on the calendar"
      eyebrow="Handoff"
      size="lg"
      footer={
        <>
          <Button variant="ghost" onClick={onCancel}>
            Not now
          </Button>
          <Button onClick={onConfirm} disabled={!view}>
            Open in Planner
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Text as="p" variant="body">
          Nothing is booked until you confirm.
        </Text>
        {loading ? <LoadingText>Asking the planner…</LoadingText> : null}
        {error ? (
          <Text as="p" variant="body" className="text-accent-red">
            {error}
          </Text>
        ) : null}
        {question && !loading ? (
          <div className="flex flex-col gap-2">
            <Text as="p" variant="prose">
              {question.prompt}
            </Text>
            <Input
              aria-label="Your answer"
              value={answer}
              onChange={(event) => setAnswer(event.target.value)}
              placeholder="One sentence"
            />
            <Button
              size="sm"
              className="self-start"
              disabled={!answer.trim() || loading}
              onClick={() => {
                const value = answer.trim();
                setAnswer("");
                void invokePlan(value);
              }}
            >
              Continue
            </Button>
          </div>
        ) : null}
        {view && !loading ? (
          <ViewComponentHost
            componentId={view.component_id}
            payload={view.params}
          />
        ) : null}
      </div>
    </Modal>
  );
}
