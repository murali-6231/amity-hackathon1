import React from "react";
import { Loader2 } from "lucide-react";
import { EmptyState } from "./EmptyState";
import { InlineAlert } from "./InlineAlert";

export interface TableColumn<T> {
  key: string;
  header: string;
  align?: "left" | "right";
  className?: string;
  headerClassName?: string;
  render: (row: T, index: number) => React.ReactNode;
}

export interface TableProps<T> {
  columns: Array<TableColumn<T>>;
  rows: T[];
  rowKey: (row: T, index: number) => string;
  selectedKey?: string | null;
  loading?: boolean;
  error?: string | null;
  emptyTitle?: string;
  emptyMessage?: string;
  emptyAction?: React.ReactNode;
  maxHeightClass?: string;
  dense?: boolean;
  /** Render without an outer border/radius so the table sits cleanly inside a parent Panel. */
  flush?: boolean;
  onRowClick?: (row: T) => void;
  className?: string;
  caption?: string;
}

export function DataTableView<T>({
  columns,
  rows,
  rowKey,
  selectedKey = null,
  loading = false,
  error = null,
  emptyTitle = "No records found",
  emptyMessage = "Nothing matches the current view or filter.",
  emptyAction,
  maxHeightClass,
  dense = false,
  flush = false,
  onRowClick,
  className = "",
  caption,
}: TableProps<T>) {
  const cellPad = dense ? "px-4 py-2.5" : "px-4 py-3";

  if (loading) {
    return (
      <div
        role="status"
        className={`${
          flush ? "bg-surface" : "rounded-panel border border-border bg-surface"
        } p-8 text-center text-cw-13 text-ink-secondary flex items-center justify-center gap-2 ${className}`}
      >
        <Loader2 className="w-4 h-4 animate-spin text-accent" aria-hidden="true" />
        <span>Loading records…</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className={flush ? "p-4" : ""}>
        <InlineAlert tone="contradiction" className={className}>
          {error}
        </InlineAlert>
      </div>
    );
  }

  if (!rows.length) {
    if (flush) {
      return (
        <div className={`px-6 py-8 space-y-2 bg-surface ${className}`}>
          <div className="space-y-1 max-w-xl">
            <h3 className="text-cw-14 font-semibold text-ink">{emptyTitle}</h3>
            <p className="text-cw-13 text-ink-secondary">{emptyMessage}</p>
          </div>
          {emptyAction && <div className="pt-1 flex flex-wrap gap-2">{emptyAction}</div>}
        </div>
      );
    }
    return (
      <EmptyState
        title={emptyTitle}
        description={emptyMessage}
        action={emptyAction}
        className={className}
      />
    );
  }

  return (
    <div
      className={`${
        flush ? "bg-surface" : "rounded-panel border border-border bg-surface overflow-hidden"
      } ${className}`}
    >
      <div className={`overflow-x-auto ${maxHeightClass ? `${maxHeightClass} overflow-y-auto` : ""}`}>
        <table className="w-full border-collapse text-cw-13">
          {caption && <caption className="sr-only">{caption}</caption>}
          <thead className="sticky top-0 z-10 bg-surface-alt border-b border-border">
            <tr>
              {columns.map((col) => (
                <th
                  key={col.key}
                  scope="col"
                  className={`${cellPad} font-semibold text-cw-13 text-ink whitespace-nowrap ${
                    col.align === "right" ? "text-right" : "text-left"
                  } ${col.headerClassName || ""}`}
                >
                  {col.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows.map((row, idx) => {
              const key = rowKey(row, idx);
              const isSelected = selectedKey !== null && key === selectedKey;
              return (
                <tr
                  key={key}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  onKeyDown={
                    onRowClick
                      ? (e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            onRowClick(row);
                          }
                        }
                      : undefined
                  }
                  tabIndex={onRowClick ? 0 : undefined}
                  aria-selected={onRowClick ? isSelected : undefined}
                  className={`transition-colors duration-150 ${
                    isSelected
                      ? "bg-accent-soft"
                      : onRowClick
                        ? "hover:bg-canvas cursor-pointer"
                        : "hover:bg-canvas"
                  }`}
                >
                  {columns.map((col) => (
                    <td
                      key={col.key}
                      className={`${cellPad} text-ink align-top ${
                        col.align === "right" ? "text-right tabular-nums" : "text-left"
                      } ${col.className || ""}`}
                    >
                      {col.render(row, idx)}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
