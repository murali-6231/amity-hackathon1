/**
 * Display-only formatters for CaseWeave badges, enum codes, and structured timestamps.
 * Never mutates stored or transmitted values.
 */

const EXACT_LABELS: Record<string, string> = {
  // Severity & priority
  HIGH: "High",
  MEDIUM: "Medium",
  LOW: "Low",
  CRITICAL: "Critical",
  INFO: "Info",
  "HIGH PRIORITY": "High priority",
  "MEDIUM PRIORITY": "Medium priority",
  "LOW PRIORITY": "Low priority",

  // Common statuses
  OPEN: "Open",
  ACTIVE: "Active",
  ARCHIVED: "Archived",
  PENDING: "Pending",
  QUEUED: "Queued",
  RUNNING: "Running",
  COMPLETED: "Completed",
  FAILED: "Failed",
  RESOLVED: "Resolved",
  UNRESOLVED: "Unresolved",
  DISMISSED: "Dismissed",
  CONFIRMED: "Confirmed",
  VERIFIED: "Verified",
  REJECTED: "Rejected",
  ACCEPTED: "Accepted",
  INCORPORATED: "Incorporated",
  RETAINED: "Retained",
  VALID: "Valid",
  INVALID: "Invalid",
  ABSTAINED: "Abstained",
  ANSWERED: "Answered",
  READY: "Ready",
  DISABLED: "Disabled",
  ENABLED: "Enabled",
  MAIN: "Main",

  // Epistemic & provenance classes
  EXTRACTED_FACT: "Extracted fact",
  DETERMINISTIC_FINDING: "Rule-based finding",
  AI_INTERPRETATION: "AI interpretation",
  UNVERIFIED_HYPOTHESIS: "Unverified hypothesis",
  SIMULATED_OUTCOME: "Simulated outcome",
  INVESTIGATOR_APPROVED: "Investigator confirmed",

  // Contradiction categories & statuses
  TIMESTAMP_CONFLICT: "Timestamp conflict",
  LOCATION_CONFLICT: "Location conflict",
  GEOTEMPORAL_CONFLICT: "Location & time conflict",
  HAVERSINE_GEOTEMPORAL_CONFLICT: "Location & time conflict",
  IDENTITY_CONFLICT: "Identity conflict",
  ACCOUNT_ATTRIBUTION_CONFLICT: "Account attribution conflict",
  TRANSCRIPT_STATEMENT_CONFLICT: "Transcript conflict",
  METADATA_CONFLICT: "Metadata conflict",
  STATEMENT_CONFLICT: "Statement conflict",
  RESOLVED_VERIFIED: "Resolved (verified)",
  RESOLVED_TIMEZONE_OR_FORMAT: "Resolved (timezone or format)",
  UNDER_REVIEW: "Under review",

  // Devil's advocate / challenges
  UNSUPPORTED_ASSUMPTION: "Unsupported assumption",
  SINGLE_SOURCE_DEPENDENCY: "Single-source dependency",
  UNVERIFIED_INFERENCE: "Unverified inference",
  MISSING_CORROBORATION: "Missing corroboration",
  CHAIN_OF_CUSTODY_GAP: "Custody gap",
  ALTERNATIVE_EXPLANATION: "Alternative explanation",
  ADDRESSED: "Addressed",
  ACKNOWLEDGED: "Acknowledged",

  // Evidence shadow / gaps
  UNAVAILABLE_RECORD: "Unavailable record",
  UNVERIFIED_ENTITY_LINK: "Unverified entity link",
  UNVERIFIED_LINK: "Unverified link",
  TEMPORAL_BLIND_SPOT: "Time gap",
  MISSING_DEVICE_EXTRACT: "Missing device extract",
  CORROBORATION_GAP: "Corroboration gap",
  ACQUIRED_OR_RESOLVED: "Acquired or resolved",
  ACCEPTED_LIMITATION: "Accepted limitation",
  NEEDS_EVIDENCE: "Needs evidence",

  // Simulations / crash test
  SOURCE_REMOVAL: "Source removal",
  TIMESTAMP_UNCERTAINTY: "Timestamp shift",
  ENTITY_SPLIT: "Entity split",
  CONTRADICTION_INJECTION: "Contradiction test",

  // Entity categories
  VEHICLE_REG: "Vehicle",
  DEVICE_ID: "Device",
  ACCOUNT_ID: "Account ID",

  // Entity proposals
  CONFIRMED_SAME: "Confirmed same",
  REJECTED_DISTINCT: "Rejected (distinct)",
  CONFLICTING_ALIAS: "Conflicting alias",

  // Feedback & validation
  NEEDS_CLARIFICATION: "Needs clarification",
  AWAITING_CLARIFICATION: "Awaiting clarification",
  QUARANTINED_FOR_REVIEW: "Quarantined for review",
  REJECTED_UNRELATED: "Rejected (unrelated)",
  SUFFICIENT_SUPPORT: "Sufficient support",
  INSUFFICIENT_EVIDENCE: "Insufficient evidence",
  CONFLICTING_EVIDENCE: "Conflicting evidence",
  PARTIAL_SUPPORT: "Partial support",

  // Disambiguation & adaptive reasoning
  PLAUSIBLE: "Plausible",
  REDUCED: "Reduced",
  CONTEXT_CONFLICT: "Context conflict",
  PRIMARY_MATCH: "Primary match",
  AMBIGUOUS: "Ambiguous",
  UNLIKELY: "Unlikely",
  INSUFFICIENT_SIGNAL: "Insufficient signal",
  NO_OP: "No change",
  "NO-OP": "No change",
  "NO-OP / CONTROL": "No change",
  INITIAL_PASS: "Initial pass",
  "INITIAL PASS": "Initial pass",
  GENUINE_LOOP: "Revision pass",
  "GENUINE LOOP": "Revision pass",

  // Datasets & learning
  LOCAL_IMPORTED: "Imported locally",
  INSUFFICIENT_GROUND_TRUTH: "Needs more verified examples",
  PROMOTED: "Promoted",
  HELD: "Held",
  REGRESSION_BLOCKED: "Blocked by regression check",
};

const ACRONYMS = new Set([
  "TZ",
  "OCR",
  "GPS",
  "CDR",
  "IP",
  "URL",
  "PDF",
  "AI",
  "CSV",
  "JSON",
  "SQL",
  "ID",
  "IDS",
  "EXIF",
  "MP4",
  "MP3",
  "WAV",
  "JPG",
  "JPEG",
  "PNG",
  "ZIP",
  "TAR",
  "RAR",
  "SMS",
  "UTC",
  "IST",
  "RAM",
  "CPU",
  "GPU",
  "SHA",
  "SHA-256",
  "IMEI",
  "MAC",
  "API",
  "MIME",
]);

/**
 * Converts internal enum codes or ALL-CAPS status strings into plain sentence-case labels.
 * Display-only: never use the return value as a request parameter or stored field.
 */
export function formatBadgeLabel(raw: string | null | undefined): string {
  if (!raw) return "Unknown";
  const trimmed = raw.trim();
  if (!trimmed) return "Unknown";

  const upperKey = trimmed.toUpperCase();
  if (EXACT_LABELS[upperKey]) {
    return EXACT_LABELS[upperKey];
  }

  const hasUnderscore = trimmed.includes("_");
  const lettersOnly = trimmed.replace(/[^a-zA-Z]/g, "");
  const isAllCaps =
    lettersOnly.length >= 2 &&
    lettersOnly === lettersOnly.toUpperCase() &&
    !ACRONYMS.has(trimmed);

  if (!hasUnderscore && !isAllCaps) {
    if (trimmed === trimmed.toLowerCase() && /^[a-z]/.test(trimmed)) {
      return trimmed.charAt(0).toUpperCase() + trimmed.slice(1);
    }
    return trimmed;
  }

  const words = trimmed
    .replace(/_/g, " ")
    .split(/\s+/)
    .filter(Boolean);

  return words
    .map((word, idx) => {
      const cleanUpper = word.toUpperCase();
      if (ACRONYMS.has(cleanUpper)) {
        return cleanUpper === "IDS" ? "IDs" : cleanUpper;
      }
      const lower = word.toLowerCase();
      if (idx === 0) {
        return lower.charAt(0).toUpperCase() + lower.slice(1);
      }
      return lower;
    })
    .join(" ");
}

const MONTHS_SHORT = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

const MONTHS_LONG = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

const ISO_DATE_ONLY_RE = /^(\d{4})[-:](\d{2})[-:](\d{2})$/;
const ISO_DATETIME_RE =
  /^(\d{4})[-:](\d{2})[-:](\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?$/i;
const DMY_DATETIME_RE =
  /^(\d{2})\/(\d{2})\/(\d{4}),?\s+(\d{2}):(\d{2})(?::(\d{2}))?\s*(Z|[+-]\d{2}:?\d{2})?$/i;

function normalizeTzToken(tz?: string | null): string | null {
  if (!tz) return null;
  const t = tz.trim();
  if (!t) return null;
  const lower = t.toLowerCase();
  if (lower === "unknown" || lower === "none" || lower === "null" || lower === "unspecified" || lower === "n/a") {
    return null;
  }
  if (t.toUpperCase() === "Z" || upperEqualsUtc(t)) {
    return "UTC";
  }
  if (/^[+-]\d{4}$/.test(t)) {
    return `${t.slice(0, 3)}:${t.slice(3)}`;
  }
  return t;
}

function upperEqualsUtc(val: string): boolean {
  const u = val.toUpperCase();
  return u === "UTC" || u === "+00:00" || u === "-00:00" || u === "+0000";
}

export interface TimestampFormatOptions {
  includeSeconds?: boolean;
  dateOnly?: boolean;
}

/**
 * Formats a structured ISO timestamp consistently while preserving its recorded timezone
 * and never implying a local timezone when none is known.
 */
export function formatStructuredTimestamp(
  raw: string | null | undefined,
  explicitTimezone?: string | null,
  options?: TimestampFormatOptions
): string {
  if (!raw) return "—";
  const trimmed = raw.trim();
  if (!trimmed) return "—";

  const dateOnlyMatch = trimmed.match(ISO_DATE_ONLY_RE);
  if (dateOnlyMatch) {
    const [, y, m, d] = dateOnlyMatch;
    const mIdx = Number(m) - 1;
    const monthName = MONTHS_SHORT[mIdx] || m;
    return `${d} ${monthName} ${y}`;
  }

  const dtMatch = trimmed.match(ISO_DATETIME_RE);
  if (dtMatch) {
    const [, y, m, d, hh, mm, ss, inlineTz] = dtMatch;
    const mIdx = Number(m) - 1;
    const monthName = MONTHS_SHORT[mIdx] || m;
    const datePart = `${d} ${monthName} ${y}`;
    if (options?.dateOnly) {
      return datePart;
    }
    const showSec = options?.includeSeconds ?? Boolean(ss);
    const timePart = showSec && ss ? `${hh}:${mm}:${ss}` : `${hh}:${mm}`;
    const tz = normalizeTzToken(inlineTz) || normalizeTzToken(explicitTimezone);
    return tz ? `${datePart}, ${timePart} ${tz}` : `${datePart}, ${timePart}`;
  }

  const dmyMatch = trimmed.match(DMY_DATETIME_RE);
  if (dmyMatch) {
    const [, d, m, y, hh, mm, ss, inlineTz] = dmyMatch;
    const mIdx = Number(m) - 1;
    const monthName = MONTHS_SHORT[mIdx] || m;
    const datePart = `${d} ${monthName} ${y}`;
    if (options?.dateOnly) {
      return datePart;
    }
    const showSec = options?.includeSeconds ?? Boolean(ss);
    const timePart = showSec && ss ? `${hh}:${mm}:${ss}` : `${hh}:${mm}`;
    const tz = normalizeTzToken(inlineTz) || normalizeTzToken(explicitTimezone);
    return tz ? `${datePart}, ${timePart} ${tz}` : `${datePart}, ${timePart}`;
  }

  // Fallback for non-ISO backend strings: return verbatim with explicit timezone if not already present.
  const tz = normalizeTzToken(explicitTimezone);
  if (tz && !trimmed.includes(tz)) {
    return `${trimmed} ${tz}`;
  }
  return trimmed;
}

/**
 * Formats only the time + recorded timezone portion for day-grouped timelines.
 * Never shifts hours into the browser's timezone and never invents a timezone when absent.
 */
export function formatStructuredTimeOnly(
  raw: string | null | undefined,
  explicitTimezone?: string | null
): string {
  if (!raw) return "Time not recorded";
  const trimmed = raw.trim();
  const dtMatch = trimmed.match(ISO_DATETIME_RE);
  if (dtMatch) {
    const [, , , , hh, mm, ss, inlineTz] = dtMatch;
    const timePart = ss ? `${hh}:${mm}:${ss}` : `${hh}:${mm}`;
    const tz = normalizeTzToken(inlineTz) || normalizeTzToken(explicitTimezone);
    return tz ? `${timePart} ${tz}` : timePart;
  }
  const dmyMatch = trimmed.match(DMY_DATETIME_RE);
  if (dmyMatch) {
    const [, , , , hh, mm, ss, inlineTz] = dmyMatch;
    const timePart = ss ? `${hh}:${mm}:${ss}` : `${hh}:${mm}`;
    const tz = normalizeTzToken(inlineTz) || normalizeTzToken(explicitTimezone);
    return tz ? `${timePart} ${tz}` : timePart;
  }
  return formatStructuredTimestamp(raw, explicitTimezone);
}

/**
 * Extracts a stable YYYY-MM-DD key and readable day heading ("20 December 2026")
 * from the recorded date components without shifting across browser timezone boundaries.
 */
export function extractStructuredDayGroup(raw: string | null | undefined): {
  key: string;
  label: string;
} {
  if (!raw) {
    return { key: "undated", label: "No timestamp recorded" };
  }
  const trimmed = raw.trim();
  const m = trimmed.match(/^(\d{4})[-:](\d{2})[-:](\d{2})/);
  if (m) {
    const [, y, mo, d] = m;
    const mIdx = Number(mo) - 1;
    const monthLong = MONTHS_LONG[mIdx] || mo;
    return {
      key: `${y}-${mo}-${d}`,
      label: `${Number(d)} ${monthLong} ${y}`,
    };
  }
  const dmy = trimmed.match(/^(\d{2})\/(\d{2})\/(\d{4})/);
  if (dmy) {
    const [, d, mo, y] = dmy;
    const mIdx = Number(mo) - 1;
    const monthLong = MONTHS_LONG[mIdx] || mo;
    return {
      key: `${y}-${mo}-${d}`,
      label: `${Number(d)} ${monthLong} ${y}`,
    };
  }
  return { key: "other", label: "Other recorded dates" };
}
