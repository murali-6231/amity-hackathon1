import React from "react";

export interface PageHeaderProps {
  title: string;
  description?: React.ReactNode;
  meta?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}

export const PageHeader: React.FC<PageHeaderProps> = ({
  title,
  description,
  meta,
  actions,
  className = "",
}) => (
  <header className={`flex flex-wrap items-start justify-between gap-4 pb-6 border-b border-border ${className}`}>
    <div className="space-y-1.5 min-w-0 max-w-3xl">
      {meta && <div className="flex flex-wrap items-center gap-2 text-cw-13 text-ink-secondary">{meta}</div>}
      <h1 className="text-cw-28 font-semibold text-ink tracking-[-0.015em]">{title}</h1>
      {description && <p className="text-cw-14 text-ink-secondary">{description}</p>}
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
  </header>
);
