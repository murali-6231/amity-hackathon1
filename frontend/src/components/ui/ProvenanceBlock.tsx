import React from "react";

export type ProvenanceKind =
  | "automated"
  | "automated_review"
  | "contradiction"
  | "confirmed"
  | "rejected"
  | "simulated";

export interface ProvenanceBlockProps {
  kind: ProvenanceKind;
  /** Optional short label overriding the default (e.g. "Rule-based check" or "Local AI note"). */
  sourceLabel?: string;
  /** Shown only when provided by the backend (never invented). */
  reviewer?: string | null;
  /** ISO or formatted timestamp; shown only when provided by the backend. */
  timestamp?: string | null;
  /** Optional right-aligned slot for status badge or action button. */
  meta?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}

const RULE_STYLES: Record<ProvenanceKind, { border: string; label: string; labelClass: string }> = {
  automated: {
    border: "border-l-2 border-dashed border-border-control",
    label: "Automated",
    labelClass: "text-ink-secondary",
  },
  automated_review: {
    border: "border-l-2 border-dashed border-review",
    label: "Automated",
    labelClass: "text-review",
  },
  contradiction: {
    border: "border-l-2 border-dashed border-contradiction",
    label: "Automated",
    labelClass: "text-contradiction",
  },
  confirmed: {
    border: "border-l-2 border-solid border-confirmed",
    label: "Investigator confirmed",
    labelClass: "text-confirmed",
  },
  rejected: {
    border: "border-l-2 border-solid border-contradiction",
    label: "Investigator rejected",
    labelClass: "text-contradiction",
  },
  simulated: {
    border: "border-l-2 border-dashed border-review",
    label: "Automated · Simulation (not evidence)",
    labelClass: "text-review",
  },
};

function formatTimestamp(raw?: string | null): string | null {
  if (!raw) return null;
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return raw;
  return d.toLocaleString(undefined, {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/**
 * The signature CaseWeave provenance element.
 * Machine-generated output carries a dashed left rule and the label "Automated".
 * Investigator-confirmed conclusions carry a solid left rule plus reviewer and time when present.
 */
export const ProvenanceBlock: React.FC<ProvenanceBlockProps> = ({
  kind,
  sourceLabel,
  reviewer,
  timestamp,
  meta,
  className = "",
  children,
}) => {
  const cfg = RULE_STYLES[kind];
  const formattedTime = formatTimestamp(timestamp);
  const showAttribution = (kind === "confirmed" || kind === "rejected") && (reviewer || formattedTime);

  return (
    <div className={`pl-4 py-1 ${cfg.border} space-y-1.5 ${className}`}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-cw-13">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
          <span className={`font-medium ${cfg.labelClass}`}>{cfg.label}</span>
          {sourceLabel && <span className="text-ink-secondary">{sourceLabel}</span>}
          {showAttribution && (
            <span className="text-ink-secondary">
              {reviewer ? reviewer : ""}
              {reviewer && formattedTime ? ", " : ""}
              {formattedTime ? <span className="font-mono">{formattedTime}</span> : null}
            </span>
          )}
        </div>
        {meta && <div className="flex flex-wrap items-center gap-2">{meta}</div>}
      </div>
      <div className="text-cw-14 text-ink">{children}</div>
    </div>
  );
};
