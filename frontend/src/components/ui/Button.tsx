import React from "react";
import { Loader2 } from "lucide-react";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type ButtonSize = "sm" | "md";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  /** Shown as tooltip and aria-description when disabled so disabled items explain why. */
  disabledReason?: string;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "bg-accent text-surface border-accent hover:bg-accent-hover hover:border-accent-hover",
  secondary:
    "bg-surface text-ink border-border-control hover:bg-canvas",
  ghost:
    "bg-transparent text-ink-secondary border-transparent hover:bg-surface-alt hover:text-ink",
  danger:
    "bg-contradiction text-surface border-contradiction hover:bg-contradiction-hover hover:border-contradiction-hover",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "h-8 px-3 text-cw-13 gap-1.5",
  md: "h-10 px-4 text-cw-14 gap-2",
};

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      variant = "secondary",
      size = "md",
      loading = false,
      disabled,
      disabledReason,
      className = "",
      type = "button",
      title,
      children,
      ...rest
    },
    ref
  ) => {
    const isDisabled = Boolean(disabled || loading);
    const resolvedTitle = isDisabled && disabledReason ? disabledReason : title;
    return (
      <button
        ref={ref}
        type={type}
        disabled={isDisabled}
        title={resolvedTitle}
        className={`inline-flex items-center justify-center rounded-control border font-medium whitespace-nowrap transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-60 ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${className}`}
        {...rest}
      >
        {loading && <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" aria-hidden="true" />}
        {children}
      </button>
    );
  }
);

Button.displayName = "Button";
