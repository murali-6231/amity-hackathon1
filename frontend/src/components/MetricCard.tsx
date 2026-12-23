import React from "react";

export type MetricAccent = "cyan" | "blue" | "teal" | "amber" | "rose" | "violet" | "neutral";

const ACCENT_STYLES: Record<MetricAccent, { value: string; border: string; iconBg: string; dot: string }> = {
  cyan: {
    value: "text-cyan-300",
    border: "border-[#1f2f47] hover:border-cyan-500/40",
    iconBg: "bg-cyan-500/10 text-cyan-300 border-cyan-500/20",
    dot: "bg-cyan-400",
  },
  blue: {
    value: "text-blue-300",
    border: "border-[#1f2f47] hover:border-blue-500/40",
    iconBg: "bg-blue-500/10 text-blue-300 border-blue-500/20",
    dot: "bg-blue-400",
  },
  teal: {
    value: "text-teal-300",
    border: "border-[#1f2f47] hover:border-teal-500/40",
    iconBg: "bg-teal-500/10 text-teal-300 border-teal-500/20",
    dot: "bg-teal-400",
  },
  amber: {
    value: "text-amber-300",
    border: "border-[#1f2f47] hover:border-amber-500/40",
    iconBg: "bg-amber-500/10 text-amber-300 border-amber-500/20",
    dot: "bg-amber-400",
  },
  rose: {
    value: "text-rose-300",
    border: "border-[#1f2f47] hover:border-rose-500/40",
    iconBg: "bg-rose-500/10 text-rose-300 border-rose-500/20",
    dot: "bg-rose-400",
  },
  violet: {
    value: "text-violet-300",
    border: "border-[#1f2f47] hover:border-violet-500/40",
    iconBg: "bg-violet-500/10 text-violet-300 border-violet-500/20",
    dot: "bg-violet-400",
  },
  neutral: {
    value: "text-slate-100",
    border: "border-[#1f2f47] hover:border-[#2d415f]",
    iconBg: "bg-slate-700/30 text-slate-300 border-slate-600/30",
    dot: "bg-slate-400",
  },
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
  const st = ACCENT_STYLES[accent];
  const isMissing = value === null || value === undefined || value === "";
  const body = (
    <div className="flex flex-col justify-between h-full gap-2">
      <div className="flex items-start justify-between gap-2">
        <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400 leading-snug">{label}</div>
        {Icon && (
          <div className={`w-7 h-7 rounded-lg border flex items-center justify-center shrink-0 ${st.iconBg}`}>
            <Icon className="w-3.5 h-3.5" />
          </div>
        )}
      </div>
      {loading ? (
        <div className="h-7 w-20 rounded bg-slate-700/40 animate-pulse" aria-label="Loading metric" />
      ) : (
        <div
          className={`font-bold tracking-tight font-mono ${
            isMissing
              ? "text-slate-500 text-lg font-medium"
              : `${typeof value === "string" && value.length > 13 ? "text-base leading-tight" : "text-2xl"} ${st.value}`
          }`}
        >
          {isMissing ? emptyLabel : value}
        </div>
      )}
      <div className="flex items-center justify-between gap-2 min-h-[16px]">
        {subtitle ? (
          <span className="text-[11px] text-slate-400 leading-snug truncate">{subtitle}</span>
        ) : (
          <span />
        )}
        {badge && (
          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-[#2d415f] bg-[#090f1a] text-[10px] font-mono text-slate-300 shrink-0">
            <span className={`w-1.5 h-1.5 rounded-full ${st.dot}`} />
            {badge}
          </span>
        )}
      </div>
    </div>
  );

  const cls = `w-full text-left bg-[#101929] border rounded-xl p-4 transition-colors ${st.border} ${
    onClick ? "cursor-pointer hover:bg-[#142034] focus:outline-none focus:ring-2 focus:ring-cyan-500/40" : ""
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
