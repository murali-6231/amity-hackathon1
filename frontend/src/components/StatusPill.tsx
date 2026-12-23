import React from "react";

export const StatusPill: React.FC<{ status: string }> = ({ status }) => {
  const s = (status || "").toLowerCase();
  let cls = "bg-slate-800/80 text-slate-200 border-slate-600/60";
  if (
    s.includes("success") ||
    s === "confirmed" ||
    s === "confirmed_same" ||
    s === "retained" ||
    s === "accepted" ||
    s === "resolved" ||
    s === "resolved_verified" ||
    s === "resolved_timezone_or_format" ||
    s === "verified" ||
    s === "acquired_or_resolved" ||
    s === "incorporated" ||
    s === "active"
  ) {
    cls = "bg-teal-500/15 text-teal-200 border-teal-500/35";
  } else if (
    s.includes("corrupt") ||
    s.includes("failed") ||
    s.includes("encrypt") ||
    s.includes("high") ||
    s === "critical" ||
    s === "rejected" ||
    s === "rejected_distinct" ||
    s === "rejected_unrelated"
  ) {
    cls = "bg-rose-500/15 text-rose-200 border-rose-500/35";
  } else if (
    s.includes("partial") ||
    s.includes("requires") ||
    s.includes("medium") ||
    s === "pending" ||
    s === "under_review" ||
    s === "needs_evidence" ||
    s === "needs_clarification" ||
    s === "awaiting_clarification" ||
    s === "unresolved" ||
    s === "accepted_limitation" ||
    s === "conflicting_alias" ||
    s === "unverified_link" ||
    s === "inferred"
  ) {
    cls = "bg-amber-500/15 text-amber-200 border-amber-500/35";
  } else if (s.includes("quarantin")) {
    cls = "bg-violet-500/15 text-violet-200 border-violet-500/35";
  } else if (s.includes("unsupported") || s.includes("low")) {
    cls = "bg-orange-500/15 text-orange-200 border-orange-500/35";
  } else if (
    s.includes("identif") ||
    s.includes("process") ||
    s.includes("info") ||
    s === "open" ||
    s === "direct record"
  ) {
    cls = "bg-cyan-500/15 text-cyan-200 border-cyan-500/35";
  } else if (s === "dismissed" || s === "archived") {
    cls = "bg-slate-700/50 text-slate-300 border-slate-500/40";
  }
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 text-[11px] font-medium rounded-full border ${cls}`}>
      {status}
    </span>
  );
};

export function formatBytes(bytes: number): string {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  let val = bytes;
  while (val >= 1024 && i < units.length - 1) {
    val /= 1024;
    i += 1;
  }
  return `${val.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}
