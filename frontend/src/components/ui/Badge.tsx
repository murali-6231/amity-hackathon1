import React from "react";

export type BadgeTone = "neutral" | "confirmed" | "review" | "contradiction" | "accent";

export interface BadgeProps {
  tone?: BadgeTone;
  dashed?: boolean;
  className?: string;
  children: React.ReactNode;
}

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: "bg-canvas text-ink-secondary border-border",
  confirmed: "bg-confirmed-bg text-confirmed border-confirmed-border",
  review: "bg-review-bg text-review border-review-border",
  contradiction: "bg-contradiction-bg text-contradiction border-contradiction-border",
  accent: "bg-accent-soft text-accent border-accent/30",
};

export const Badge: React.FC<BadgeProps> = ({
  tone = "neutral",
  dashed = false,
  className = "",
  children,
}) => (
  <span
    className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-control border text-cw-13 font-medium whitespace-nowrap ${
      dashed ? "border-dashed" : ""
    } ${TONE_CLASSES[tone]} ${className}`}
  >
    {children}
  </span>
);
