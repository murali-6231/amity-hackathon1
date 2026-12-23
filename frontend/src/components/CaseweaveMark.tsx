import React from "react";
import { TOKENS } from "../tokens";

interface Props {
  className?: string;
}

/**
 * CaseWeave brand mark for light surfaces: dark ink C-arc interwoven with accent thread.
 */
export const CaseweaveMark: React.FC<Props> = ({ className = "w-6 h-6" }) => (
  <svg
    viewBox="0 0 28 28"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    className={className}
    aria-hidden="true"
  >
    <path
      d="M19.5 7.2A9.5 9.5 0 1 0 19.5 20.8"
      stroke={TOKENS.ink}
      strokeWidth="2.2"
      strokeLinecap="square"
    />
    <path
      d="M11.2 10.5L14.7 18.2L18 12.2L21.3 18.2L24.8 10.5"
      stroke={TOKENS.accent}
      strokeWidth="2.1"
      strokeLinecap="square"
      strokeLinejoin="miter"
    />
  </svg>
);
