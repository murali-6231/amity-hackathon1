import React, { useEffect, useRef } from "react";
import { X } from "lucide-react";
import { Button } from "./Button";

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

function useDialogFocus(open: boolean, containerRef: React.RefObject<HTMLDivElement | null>, onClose: () => void) {
  const prevFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;
    prevFocusRef.current = document.activeElement as HTMLElement | null;

    const timer = window.setTimeout(() => {
      const container = containerRef.current;
      if (!container) return;
      const auto = container.querySelector<HTMLElement>("[data-autofocus]");
      const first = auto || container.querySelector<HTMLElement>(FOCUSABLE_SELECTOR);
      (first || container).focus();
    }, 0);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
        return;
      }
      if (e.key === "Tab" && containerRef.current) {
        const focusables = Array.from(
          containerRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)
        ).filter((el) => el.offsetParent !== null);
        if (focusables.length === 0) {
          e.preventDefault();
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("keydown", onKeyDown);
      prevFocusRef.current?.focus?.();
    };
  }, [open, containerRef, onClose]);
}

export interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: React.ReactNode;
  description?: React.ReactNode;
  footer?: React.ReactNode;
  maxWidthClass?: string;
  children: React.ReactNode;
  titleId?: string;
}

export const Dialog: React.FC<DialogProps> = ({
  open,
  onClose,
  title,
  description,
  footer,
  maxWidthClass = "max-w-lg",
  children,
  titleId = "cw-dialog-title",
}) => {
  const panelRef = useRef<HTMLDivElement | null>(null);
  useDialogFocus(open, panelRef, onClose);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ backgroundColor: "var(--cw-backdrop)" }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className={`w-full ${maxWidthClass} bg-surface border border-border rounded-panel shadow-overlay overflow-hidden flex flex-col max-h-[90vh]`}
      >
        <div className="px-6 py-4 border-b border-border flex items-start justify-between gap-4">
          <div className="space-y-1 min-w-0">
            <h2 id={titleId} className="text-cw-16 font-semibold text-ink">
              {title}
            </h2>
            {description && <p className="text-cw-13 text-ink-secondary">{description}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="p-1.5 rounded-control text-ink-secondary hover:text-ink hover:bg-surface-alt shrink-0"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <div className="p-6 overflow-y-auto space-y-4">{children}</div>

        {footer && (
          <div className="px-6 py-4 border-t border-border bg-canvas flex flex-wrap justify-end gap-2">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
};

export interface DrawerProps {
  open: boolean;
  onClose: () => void;
  title: React.ReactNode;
  headerMeta?: React.ReactNode;
  maxWidthClass?: string;
  children: React.ReactNode;
  ariaLabel: string;
}

export const Drawer: React.FC<DrawerProps> = ({
  open,
  onClose,
  title,
  headerMeta,
  maxWidthClass = "max-w-2xl",
  children,
  ariaLabel,
}) => {
  const panelRef = useRef<HTMLDivElement | null>(null);
  useDialogFocus(open, panelRef, onClose);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end"
      style={{ backgroundColor: "var(--cw-backdrop)" }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={ariaLabel}
        tabIndex={-1}
        className={`w-full ${maxWidthClass} h-full bg-surface border-l border-border shadow-overlay flex flex-col`}
      >
        <div className="px-6 py-4 border-b border-border flex items-start justify-between gap-4">
          <div className="space-y-1 min-w-0">
            {headerMeta && <div className="flex flex-wrap items-center gap-2">{headerMeta}</div>}
            <h2 className="text-cw-16 font-semibold text-ink break-words">{title}</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close panel"
            className="p-1.5 rounded-control text-ink-secondary hover:text-ink hover:bg-surface-alt shrink-0"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-6 space-y-6">{children}</div>
      </div>
    </div>
  );
};

export interface ConfirmDialogProps {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void | Promise<void>;
  title: string;
  description: React.ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  danger?: boolean;
  busy?: boolean;
}

export const ConfirmDialog: React.FC<ConfirmDialogProps> = ({
  open,
  onClose,
  onConfirm,
  title,
  description,
  confirmLabel,
  cancelLabel = "Cancel",
  danger = false,
  busy = false,
}) => (
  <Dialog
    open={open}
    onClose={onClose}
    title={title}
    titleId="cw-confirm-dialog-title"
    maxWidthClass="max-w-md"
    footer={
      <>
        <Button variant="secondary" onClick={onClose} disabled={busy}>
          {cancelLabel}
        </Button>
        <Button
          variant={danger ? "danger" : "primary"}
          loading={busy}
          onClick={() => void onConfirm()}
          data-autofocus
        >
          {confirmLabel}
        </Button>
      </>
    }
  >
    <p className="text-cw-14 text-ink-secondary leading-relaxed">{description}</p>
  </Dialog>
);
