import React from "react";
import { AlertCircle, RefreshCw } from "lucide-react";

export interface DataTableColumn<T> {
  key: string;
  header: string;
  align?: "left" | "center" | "right";
  className?: string;
  headerClassName?: string;
  render: (row: T, index: number) => React.ReactNode;
}

export interface DataTableProps<T> {
  columns: Array<DataTableColumn<T>>;
  rows: T[];
  rowKey: (row: T, index: number) => string;
  loading?: boolean;
  error?: string | null;
  emptyTitle?: string;
  emptyMessage?: string;
  maxHeightClass?: string;
  dense?: boolean;
  onRowClick?: (row: T) => void;
  className?: string;
}

const ALIGN_CLS = {
  left: "text-left",
  center: "text-center",
  right: "text-right",
};

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  loading = false,
  error = null,
  emptyTitle = "No records recorded",
  emptyMessage = "No persisted items match the current view or filter.",
  maxHeightClass,
  dense = false,
  onRowClick,
  className = "",
}: DataTableProps<T>) {
  const cellPad = dense ? "px-3 py-2" : "px-4 py-2.5";

  if (loading) {
    return (
      <div className={`rounded-xl border border-[#1f2f47] bg-[#090f1a] p-8 text-center text-xs text-slate-400 ${className}`}>
        <RefreshCw className="w-4 h-4 animate-spin text-cyan-400 mx-auto mb-2" />
        Loading records...
      </div>
    );
  }

  if (error) {
    return (
      <div className={`rounded-xl border border-rose-500/30 bg-rose-950/30 p-4 text-xs text-rose-200 flex items-start gap-2.5 ${className}`}>
        <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
        <span>{error}</span>
      </div>
    );
  }

  if (!rows.length) {
    return (
      <div className={`rounded-xl border border-dashed border-[#2d415f] bg-[#090f1a]/60 p-8 text-center space-y-1 ${className}`}>
        <div className="text-xs font-semibold text-slate-200">{emptyTitle}</div>
        <div className="text-[11px] text-slate-400 max-w-md mx-auto">{emptyMessage}</div>
      </div>
    );
  }

  return (
    <div className={`rounded-xl border border-[#1f2f47] bg-[#0c1320] overflow-hidden ${className}`}>
      <div className={`overflow-x-auto ${maxHeightClass ? `${maxHeightClass} overflow-y-auto` : ""}`}>
        <table className="w-full text-xs border-collapse">
          <thead className="sticky top-0 z-10 bg-[#142034] border-b border-[#1f2f47]">
            <tr>
              {columns.map((col) => (
                <th
                  key={col.key}
                  className={`${cellPad} font-semibold uppercase tracking-wider text-[10px] text-slate-400 whitespace-nowrap ${
                    ALIGN_CLS[col.align || "left"]
                  } ${col.headerClassName || ""}`}
                >
                  {col.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1a273d]">
            {rows.map((row, idx) => (
              <tr
                key={rowKey(row, idx)}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={`transition-colors ${
                  onRowClick
                    ? "cursor-pointer hover:bg-[#162236]/80"
                    : "hover:bg-[#121d30]"
                }`}
              >
                {columns.map((col) => (
                  <td
                    key={col.key}
                    className={`${cellPad} text-slate-200 align-top ${ALIGN_CLS[col.align || "left"]} ${col.className || ""}`}
                  >
                    {col.render(row, idx)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
