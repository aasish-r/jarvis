import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useGCalConnection } from "../hooks/useGCalConnection";
import { useGuidelines } from "../hooks/useGuidelines";

interface PlannerSetupCardProps {
  hasScheduledBlocks: boolean;
  onDismiss: () => void;
}

interface Step {
  label: string;
  description: string;
  ctaLabel?: string;
  ctaAction?: () => void;
}

export function PlannerSetupCard({
  hasScheduledBlocks,
  onDismiss,
}: PlannerSetupCardProps) {
  const navigate = useNavigate();
  const gcalConnection = useGCalConnection();
  const { guidelines } = useGuidelines();
  const [fading, setFading] = useState(false);
  const autoDismissRef = useRef(false);

  const isGCalConnected = gcalConnection.data?.status === "connected";
  const hasGuidelines = guidelines.length > 0;

  const stepComplete = [
    true, // Step 1: Account (always complete)
    isGCalConnected,
    hasScheduledBlocks,
    hasGuidelines,
  ];

  const allComplete = stepComplete.every(Boolean);

  const handleDismiss = useCallback(() => {
    setFading(true);
    setTimeout(() => {
      onDismiss();
    }, 300);
  }, [onDismiss]);

  // Auto-dismiss when all steps complete
  useEffect(() => {
    if (allComplete && !autoDismissRef.current) {
      autoDismissRef.current = true;
      const timer = setTimeout(() => {
        handleDismiss();
      }, 500);
      return () => clearTimeout(timer);
    }
  }, [allComplete, handleDismiss]);

  const steps: Step[] = [
    {
      label: "Create your account",
      description: "You're signed in and ready to go.",
    },
    {
      label: "Connect Google Calendar",
      description: "Import your meetings so Jarvis can plan around them.",
      ctaLabel: "Connect Google Calendar",
      ctaAction: () => navigate("/settings"),
    },
    {
      label: "Schedule your first task",
      description: "Drag a task from the rail onto the time grid.",
      ctaLabel: "Schedule your first task",
      ctaAction: handleDismiss,
    },
    {
      label: "Set up Guidelines",
      description: "Tell Jarvis how you want to spend your time.",
      ctaLabel: "Set up Guidelines",
      ctaAction: () => navigate("/guidelines"),
    },
  ];

  // Active step is the first incomplete step (skip step 0 which is always done)
  const activeIndex = stepComplete.findIndex((done) => !done);

  return (
    <div
      className={`transition-all duration-300 ease-out ${
        fading
          ? "opacity-0 scale-[0.96] -translate-y-2 pointer-events-none"
          : "opacity-100 scale-100 translate-y-0"
      }`}
    >
      <div className="bg-bg-card border border-border-default rounded-lg shadow-[0_4px_12px_rgba(45,42,38,0.08)] p-7 max-w-[400px] w-full">
        <h2 className="font-serif text-[18px] font-normal text-text-primary mb-4">
          Get started with your planner
        </h2>

        <div className="space-y-4">
          {steps.map((step, index) => {
            const isDone = stepComplete[index];
            const isActive = index === activeIndex;

            return (
              <div key={index} className="flex items-start gap-3">
                {/* Step icon */}
                {isDone ? (
                  <div className="w-7 h-7 rounded-full bg-accent-gold flex items-center justify-center flex-shrink-0">
                    <svg
                      width="12"
                      height="10"
                      viewBox="0 0 12 10"
                      fill="none"
                      className="text-white"
                    >
                      <path
                        d="M1 5L4.5 8.5L11 1.5"
                        stroke="currentColor"
                        strokeWidth="2"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      />
                    </svg>
                  </div>
                ) : isActive ? (
                  <div className="w-7 h-7 rounded-full bg-bg-chip border-[1.5px] border-accent-gold-pale flex items-center justify-center flex-shrink-0">
                    <span className="text-[11px] font-medium text-accent-gold">
                      {index + 1}
                    </span>
                  </div>
                ) : (
                  <div className="w-7 h-7 rounded-full bg-bg-chip flex items-center justify-center flex-shrink-0">
                    <span className="text-[11px] font-medium text-text-disabled">
                      {index + 1}
                    </span>
                  </div>
                )}

                {/* Step content */}
                <div className="flex-1 min-w-0">
                  <p
                    className={`text-[11px] font-medium leading-snug ${
                      isDone
                        ? "text-text-muted line-through"
                        : isActive
                          ? "text-text-primary"
                          : "text-text-disabled"
                    }`}
                  >
                    {step.label}
                  </p>
                  <p
                    className={`text-[10px] leading-snug mt-0.5 ${
                      isDone || !isActive
                        ? "text-text-muted"
                        : "text-text-secondary"
                    }`}
                  >
                    {step.description}
                  </p>

                  {/* CTA button -- only for the active step */}
                  {isActive && step.ctaLabel && step.ctaAction && (
                    <button
                      type="button"
                      onClick={step.ctaAction}
                      className="mt-2 px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
                    >
                      {step.ctaLabel}
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {/* Dismiss link */}
        <div className="mt-5 text-center">
          <button
            type="button"
            onClick={handleDismiss}
            className="text-[11px] text-text-muted hover:text-text-primary transition-colors"
          >
            I'll set this up later &mdash; show me the planner
          </button>
        </div>
      </div>
    </div>
  );
}
