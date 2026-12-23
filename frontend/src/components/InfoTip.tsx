import React from "react";
import { HelpCircle } from "lucide-react";

export const InfoTip: React.FC<{ text: string }> = ({ text }) => (
  <span
    tabIndex={0}
    aria-label={text}
    className="inline-flex items-center group relative cursor-help align-middle ml-1 rounded-control"
  >
    <HelpCircle
      className="w-3.5 h-3.5 text-ink-secondary group-hover:text-accent group-focus-visible:text-accent transition-colors duration-150"
      aria-hidden="true"
    />
    <span
      role="tooltip"
      className="pointer-events-none opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100 transition-opacity duration-150 absolute bottom-full left-1/2 -translate-x-1/2 mb-2 w-64 p-3 rounded-panel bg-surface border border-border text-ink text-cw-13 font-normal leading-relaxed shadow-overlay z-40"
    >
      {text}
    </span>
  </span>
);
