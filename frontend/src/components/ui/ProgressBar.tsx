import React from "react";
import { Check } from "lucide-react";

export interface ProgressStep {
  id: string;
  label: string;
  status: "done" | "current" | "upcoming";
  disabled?: boolean;
  disabledReason?: string;
  onClick: () => void;
}

export interface ProgressBarProps {
  steps: ProgressStep[];
  className?: string;
}

export const ProgressBar: React.FC<ProgressBarProps> = ({ steps, className = "" }) => (
  <nav aria-label="Case progress" className={`flex flex-wrap items-center gap-x-2 gap-y-1 ${className}`}>
    {steps.map((step, idx) => (
      <React.Fragment key={step.id}>
        <button
          type="button"
          disabled={step.disabled}
          title={step.disabled ? step.disabledReason : step.label}
          aria-current={step.status === "current" ? "step" : undefined}
          onClick={step.onClick}
          className={`inline-flex items-center gap-1.5 px-2 py-1 rounded-control text-cw-13 transition-colors duration-150 ${
            step.status === "done"
              ? "text-confirmed font-medium hover:bg-confirmed-bg"
              : step.status === "current"
                ? "text-accent font-semibold bg-accent-soft"
                : step.disabled
                  ? "text-ink-disabled cursor-not-allowed"
                  : "text-ink-secondary hover:text-ink hover:bg-surface-alt"
          }`}
        >
          {step.status === "done" ? (
            <Check className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
          ) : (
            <span
              aria-hidden="true"
              className={`w-2 h-2 rounded-full shrink-0 ${
                step.status === "current" ? "bg-accent" : "border border-border-control bg-surface"
              }`}
            />
          )}
          <span>{step.label}</span>
        </button>
        {idx < steps.length - 1 && (
          <span
            aria-hidden="true"
            className={`w-4 h-px shrink-0 hidden sm:inline-block ${
              step.status === "done" ? "bg-confirmed-border" : "bg-border"
            }`}
          />
        )}
      </React.Fragment>
    ))}
  </nav>
);
