import React, { createContext, useContext, useRef } from "react";
import type { NavSectionId, TabDefinition } from "../../navigation";

export interface SubNavProps {
  ariaLabel: string;
  tabs: TabDefinition[];
  activeId: NavSectionId;
  onSelect: (id: NavSectionId) => void;
  className?: string;
}

export const PageSubNavContext = createContext<Omit<SubNavProps, "className"> | null>(null);

export function usePageSubNav(): Omit<SubNavProps, "className"> | null {
  return useContext(PageSubNavContext);
}

export const SubNav: React.FC<SubNavProps> = ({
  ariaLabel,
  tabs,
  activeId,
  onSelect,
  className = "",
}) => {
  const listRef = useRef<HTMLDivElement | null>(null);

  const handleKeyDown = (e: React.KeyboardEvent, idx: number) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft" && e.key !== "Home" && e.key !== "End") {
      return;
    }
    e.preventDefault();
    const nextIdx =
      e.key === "ArrowRight"
        ? (idx + 1) % tabs.length
        : e.key === "ArrowLeft"
          ? (idx - 1 + tabs.length) % tabs.length
          : e.key === "Home"
            ? 0
            : tabs.length - 1;
    onSelect(tabs[nextIdx].id);
    const buttons = listRef.current?.querySelectorAll<HTMLButtonElement>("button[role='tab']");
    buttons?.[nextIdx]?.focus();
  };

  return (
    <div
      ref={listRef}
      role="tablist"
      aria-label={ariaLabel}
      className={`border-b border-border flex flex-wrap gap-x-5 gap-y-1 ${className}`}
    >
      {tabs.map((tab, idx) => {
        const active = tab.id === activeId;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={active}
            tabIndex={active ? 0 : -1}
            data-subnav-id={tab.id}
            onClick={() => onSelect(tab.id)}
            onKeyDown={(e) => handleKeyDown(e, idx)}
            className={`relative py-2.5 text-cw-13 whitespace-nowrap transition-colors duration-150 -mb-px border-b-2 ${
              active
                ? "border-accent text-accent font-semibold"
                : "border-transparent text-ink-secondary hover:text-ink hover:border-border-control font-medium"
            }`}
          >
            {tab.label}
          </button>
        );
      })}
    </div>
  );
};
