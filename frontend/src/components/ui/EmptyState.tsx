import React from "react";

export interface EmptyStateProps {
  title: string;
  description: string;
  action?: React.ReactNode;
  className?: string;
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  title,
  description,
  action,
  className = "",
}) => (
  <div className={`bg-surface border border-border rounded-panel px-6 py-8 space-y-3 ${className}`}>
    <div className="space-y-1 max-w-xl">
      <h3 className="text-cw-16 font-semibold text-ink">{title}</h3>
      <p className="text-cw-14 text-ink-secondary">{description}</p>
    </div>
    {action && <div className="pt-1 flex flex-wrap gap-2">{action}</div>}
  </div>
);
