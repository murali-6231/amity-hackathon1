import React from "react";
import { SubNav, usePageSubNav } from "./SubNav";

export interface PageHeaderProps {
  title: string;
  description?: React.ReactNode;
  meta?: React.ReactNode;
  actions?: React.ReactNode;
  hideSubNav?: boolean;
  className?: string;
}

export const PageHeader: React.FC<PageHeaderProps> = ({
  title,
  description,
  meta,
  actions,
  hideSubNav = false,
  className = "",
}) => {
  const subNav = usePageSubNav();
  const renderTabs = Boolean(subNav && !hideSubNav);

  return (
    <header className={`${renderTabs ? "space-y-4" : "pb-5 border-b border-border"} ${className}`}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1.5 flex-1 min-w-[260px] max-w-2xl">
          {meta && <div className="flex flex-wrap items-center gap-2 text-cw-13 text-ink-secondary">{meta}</div>}
          <h1 className="text-cw-28 font-semibold text-ink tracking-[-0.015em]">{title}</h1>
          {description && <p className="text-cw-14 text-ink-secondary">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
      </div>
      {renderTabs && subNav && (
        <SubNav
          ariaLabel={subNav.ariaLabel}
          tabs={subNav.tabs}
          activeId={subNav.activeId}
          onSelect={subNav.onSelect}
        />
      )}
    </header>
  );
};
