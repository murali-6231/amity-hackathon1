import React from "react";
import { DataTableView, type TableColumn } from "./ui/DataTable";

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
  flush?: boolean;
  onRowClick?: (row: T) => void;
  className?: string;
}

/** Compatibility adapter delegating to ui/DataTableView while pages migrate individually. */
export function DataTable<T>({ columns, ...rest }: DataTableProps<T>) {
  const mapped: Array<TableColumn<T>> = columns.map((col) => ({
    key: col.key,
    header: col.header,
    align: col.align === "right" ? "right" : "left",
    className: col.className,
    headerClassName: col.headerClassName,
    render: col.render,
  }));
  return <DataTableView columns={mapped} {...rest} />;
}
