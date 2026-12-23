import React from "react";
import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";

export type AlertTone = "info" | "success" | "review" | "contradiction";

export interface InlineAlertProps {
  tone?: AlertTone;
  title?: string;
  onDismiss?: () => void;
  className?: string;
  children: React.ReactNode;
}

const ALERT_STYLES: Record<AlertTone, { box: string; icon: React.ComponentType<{ className?: string }>; role: "alert" | "status" }> = {
  info: {
    box: "bg-accent-soft border-accent/25 text-ink",
    icon: Info,
    role: "status",
  },
  success: {
    box: "bg-confirmed-bg border-confirmed-border text-ink",
    icon: CheckCircle2,
    role: "status",
  },
  review: {
    box: "bg-review-bg border-review-border text-ink",
    icon: AlertCircle,
    role: "status",
  },
  contradiction: {
    box: "bg-contradiction-bg border-contradiction-border text-ink",
    icon: AlertCircle,
    role: "alert",
  },
};

export const InlineAlert: React.FC<InlineAlertProps> = ({
  tone = "info",
  title,
  onDismiss,
  className = "",
  children,
}) => {
  const cfg = ALERT_STYLES[tone];
  const Icon = cfg.icon;
  return (
    <div
      role={cfg.role}
      className={`rounded-panel border px-4 py-3 text-cw-13 flex items-start justify-between gap-3 ${cfg.box} ${className}`}
    >
      <div className="flex items-start gap-2.5 min-w-0">
        <Icon className="w-4 h-4 shrink-0 mt-0.5 text-ink-secondary" aria-hidden="true" />
        <div className="space-y-0.5 min-w-0">
          {title && <div className="font-semibold text-ink">{title}</div>}
          <div className="text-ink leading-relaxed">{children}</div>
        </div>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss message"
          className="p-1 rounded-control text-ink-secondary hover:text-ink hover:bg-surface/70 shrink-0"
        >
          <X className="w-3.5 h-3.5" aria-hidden="true" />
        </button>
      )}
    </div>
  );
};
