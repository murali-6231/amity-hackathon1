import React from "react";
import { formatBadgeLabel } from "../formatters";
import { Badge, type BadgeTone } from "./ui/Badge";

export type MetricAccent =
  | "brass"
  | "success"
  | "warning"
  | "danger"
  | "neutral"
  | "cyan"
  | "blue"
  | "teal"
  | "amber"
  | "rose"
  | "violet";

const ACCENT_VALUE_STYLES: Record<MetricAccent, string> = {
  brass: "text-accent",
  cyan: "text-accent",
  blue: "text-accent",
  success: "text-confirmed",
  teal: "text-confirmed",
  warning: "text-review",
  amber: "text-review",
  danger: "text-contradiction",
  rose: "text-contradiction",
  violet: "text-ink",
  neutral: "text-ink",
};

const ACCENT_BADGE_TONES: Record<MetricAccent, BadgeTone> = {
  brass: "accent",
  cyan: "accent",
  blue: "accent",
  success: "confirmed",
  teal: "confirmed",
  warning: "review",
  amber: "review",
  danger: "contradiction",
  rose: "contradiction",
  violet: "neutral",
  neutral: "neutral",
};

export interface MetricCardProps {
  label: string;
  value: string | number | null | undefined;
  subtitle?: string;
  emptyLabel?: string;
  accent?: MetricAccent;
  badge?: string;
  icon?: React.ComponentType<{ className?: string }>;
  onClick?: () => void;
  loading?: boolean;
  className?: string;
}

export const MetricCard: React.FC<MetricCardProps> = ({
  label,
  value,
  subtitle,
  emptyLabel = "Unavailable",
  accent = "neutral",
  badge,
  icon: Icon,
  onClick,
  loading = false,
  className = "",
}) => {
  const isMissing = value === null || value === undefined || value === "";
  const rawString = typeof value === "string" ? value : "";
  const displayValue =
    typeof value === "string" && value.length > 0 && value.length <= 28
      ? formatBadgeLabel(value)
      : value;
  const valueCls = ACCENT_VALUE_STYLES[accent] || "text-ink";

  const body = (
    <div className="flex flex-col justify-between h-full gap-1.5">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 min-w-0">
          {Icon && <Icon className="w-3.5 h-3.5 text-ink-secondary shrink-0" aria-hidden="true" />}
          <span className="text-cw-13 font-medium text-ink-secondary leading-snug">{label}</span>
        </div>
        {badge && <Badge tone={ACCENT_BADGE_TONES[accent]}>{formatBadgeLabel(badge)}</Badge>}
      </div>

      {loading ? (
        <div className="text-cw-14 text-ink-secondary py-1" aria-label="Loading metric">
          Loading…
        </div>
      ) : (
        <div
          className={`font-semibold tracking-tight tabular-nums ${
            isMissing
              ? "text-ink-secondary text-cw-14 font-normal"
              : `${rawString.length > 14 ? "text-cw-14 leading-snug" : "text-cw-20 leading-tight"} ${valueCls}`
          }`}
        >
          {isMissing ? emptyLabel : displayValue}
        </div>
      )}

      {subtitle ? <span className="text-cw-13 text-ink-secondary leading-snug">{subtitle}</span> : null}
    </div>
  );

  const cls = `w-full text-left bg-surface border border-border rounded-panel p-4 transition-colors duration-150 ${
    onClick ? "cursor-pointer hover:bg-canvas hover:border-border-control" : ""
  } ${className}`;

  if (onClick) {
    return (
      <button type="button" onClick={onClick} className={cls}>
        {body}
      </button>
    );
  }
  return <div className={cls}>{body}</div>;
};
