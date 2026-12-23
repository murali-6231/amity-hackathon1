import React from "react";

export interface PanelProps {
  title?: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  padded?: boolean;
  className?: string;
  children: React.ReactNode;
}

export const Panel: React.FC<PanelProps> = ({
  title,
  description,
  actions,
  padded = true,
  className = "",
  children,
}) => (
  <section className={`bg-surface border border-border rounded-panel overflow-hidden ${className}`}>
    {(title || description || actions) && (
      <div className="px-6 py-4 border-b border-border flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1 min-w-0">
          {title && <h2 className="text-cw-16 font-semibold text-ink">{title}</h2>}
          {description && <p className="text-cw-13 text-ink-secondary">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
      </div>
    )}
    <div className={padded ? "p-6" : ""}>{children}</div>
  </section>
);
