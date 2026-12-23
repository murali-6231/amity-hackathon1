import React from "react";

interface FieldProps {
  id: string;
  label: string;
  required?: boolean;
  hint?: string;
  error?: string | null;
  children: React.ReactNode;
  className?: string;
}

export const Field: React.FC<FieldProps> = ({
  id,
  label,
  required = false,
  hint,
  error,
  children,
  className = "",
}) => (
  <div className={`space-y-1.5 ${className}`}>
    <label htmlFor={id} className="block text-cw-13 font-medium text-ink">
      {label}
      {required && <span className="text-contradiction ml-1" aria-hidden="true">*</span>}
    </label>
    {children}
    {error ? (
      <p id={`${id}-error`} role="alert" className="text-cw-13 text-contradiction">
        {error}
      </p>
    ) : hint ? (
      <p id={`${id}-hint`} className="text-cw-13 text-ink-secondary">
        {hint}
      </p>
    ) : null}
  </div>
);

const CONTROL_BASE =
  "w-full rounded-control border border-border-control bg-surface text-ink text-cw-14 placeholder:text-ink-secondary transition-colors duration-150 disabled:bg-canvas disabled:text-ink-disabled disabled:cursor-not-allowed";

export const Input = React.forwardRef<
  HTMLInputElement,
  React.InputHTMLAttributes<HTMLInputElement> & { invalid?: boolean }
>(({ className = "", invalid = false, ...rest }, ref) => (
  <input
    ref={ref}
    aria-invalid={invalid || undefined}
    className={`${CONTROL_BASE} h-10 pl-3 pr-8 ${invalid ? "border-contradiction" : ""} ${className}`}
    {...rest}
  />
));
Input.displayName = "Input";

export const Select = React.forwardRef<
  HTMLSelectElement,
  React.SelectHTMLAttributes<HTMLSelectElement> & { invalid?: boolean }
>(({ className = "", invalid = false, children, ...rest }, ref) => (
  <select
    ref={ref}
    aria-invalid={invalid || undefined}
    className={`${CONTROL_BASE} h-10 pl-3 pr-8 ${invalid ? "border-contradiction" : ""} ${className}`}
    {...rest}
  >
    {children}
  </select>
));
Select.displayName = "Select";

export const Textarea = React.forwardRef<
  HTMLTextAreaElement,
  React.TextareaHTMLAttributes<HTMLTextAreaElement> & { invalid?: boolean }
>(({ className = "", invalid = false, ...rest }, ref) => (
  <textarea
    ref={ref}
    aria-invalid={invalid || undefined}
    className={`${CONTROL_BASE} px-3 py-2 ${invalid ? "border-contradiction" : ""} ${className}`}
    {...rest}
  />
));
Textarea.displayName = "Textarea";

export interface CheckboxProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "type"> {
  label: React.ReactNode;
}

export const Checkbox: React.FC<CheckboxProps> = ({ label, className = "", id, ...rest }) => (
  <label
    htmlFor={id}
    className={`inline-flex items-start gap-2 text-cw-13 text-ink cursor-pointer select-none ${
      rest.disabled ? "opacity-60 cursor-not-allowed text-ink-disabled" : ""
    } ${className}`}
  >
    <input
      id={id}
      type="checkbox"
      className="mt-0.5 h-4 w-4 rounded-sm border border-border-control text-accent shrink-0"
      {...rest}
    />
    <span>{label}</span>
  </label>
);
