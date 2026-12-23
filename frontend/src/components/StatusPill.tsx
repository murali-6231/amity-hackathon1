import React from "react";
import { formatBadgeLabel } from "../formatters";
import { Badge, type BadgeTone } from "./ui/Badge";

export const StatusPill: React.FC<{ status: string }> = ({ status }) => {
  const s = (status || "").toLowerCase();
  let tone: BadgeTone = "neutral";
  let dashed = false;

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
    s === "active" ||
    s === "valid" ||
    s === "answered" ||
    s === "addressed" ||
    s === "promoted"
  ) {
    tone = "confirmed";
  } else if (
    s.includes("corrupt") ||
    s.includes("failed") ||
    s.includes("encrypt") ||
    s.includes("high") ||
    s === "critical" ||
    s === "rejected" ||
    s === "rejected_distinct" ||
    s === "rejected_unrelated" ||
    s === "invalid" ||
    s === "context_conflict"
  ) {
    tone = "contradiction";
  } else if (
    s.includes("partial") ||
    s.includes("requires") ||
    s.includes("medium") ||
    s.includes("unsupported") ||
    s === "pending" ||
    s === "under_review" ||
    s === "needs_evidence" ||
    s === "needs_clarification" ||
    s === "awaiting_clarification" ||
    s === "unresolved" ||
    s === "accepted_limitation" ||
    s === "conflicting_alias" ||
    s === "unverified_link" ||
    s === "inferred" ||
    s === "abstained" ||
    s === "ambiguous" ||
    s === "reduced"
  ) {
    tone = "review";
  } else if (s.includes("quarantin")) {
    tone = "review";
    dashed = true;
  } else if (
    s.includes("identif") ||
    s.includes("process") ||
    s.includes("info") ||
    s === "open" ||
    s === "direct record" ||
    s === "plausible" ||
    s === "primary_match"
  ) {
    tone = "accent";
  }

  return (
    <Badge tone={tone} dashed={dashed}>
      {formatBadgeLabel(status)}
    </Badge>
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
