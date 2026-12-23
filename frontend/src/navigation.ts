import type { SectionId } from "./types";

/** Frontend-only navigation IDs (includes the consolidated System status default tab without modifying SectionId). */
export type NavSectionId = SectionId | "system-status";

export type ParentNavId =
  | "overview"
  | "cases"
  | "evidence"
  | "processing"
  | "timeline"
  | "entities"
  | "connections"
  | "anomalies"
  | "ai-investigation"
  | "search"
  | "reports"
  | "audit"
  | "datasets"
  | "system-status";

export interface TabDefinition {
  id: NavSectionId;
  label: string;
}

export const ANOMALIES_TABS: TabDefinition[] = [
  { id: "anomalies", label: "Anomalies" },
  { id: "contradictions", label: "Contradictions" },
  { id: "hypotheses", label: "Hypotheses" },
  { id: "challenges", label: "Challenges" },
  { id: "shadow", label: "Evidence gaps" },
  { id: "crashtest", label: "Simulations" },
  { id: "robustness", label: "Robustness" },
];

export const AI_INVESTIGATION_TABS: TabDefinition[] = [
  { id: "ai-investigation", label: "Ask" },
  { id: "justification", label: "Justification" },
  { id: "feedback", label: "Feedback" },
  { id: "feedback-validation", label: "Validation" },
  { id: "disambiguation", label: "Case matching" },
  { id: "adaptive-reasoning", label: "Revisions" },
];

export const SYSTEM_STATUS_TABS: TabDefinition[] = [
  { id: "system-status", label: "Runtime & scorer" },
  { id: "settings", label: "Settings" },
  { id: "sovereign", label: "Models & benchmarks" },
  { id: "learning-admin", label: "Learning & policy" },
  { id: "intelligence-dashboard", label: "Metrics" },
];

const ANOMALIES_IDS = new Set<NavSectionId>(ANOMALIES_TABS.map((t) => t.id));
const AI_IDS = new Set<NavSectionId>(AI_INVESTIGATION_TABS.map((t) => t.id));
const SYSTEM_IDS = new Set<NavSectionId>(SYSTEM_STATUS_TABS.map((t) => t.id));

export const GLOBAL_SECTIONS = new Set<NavSectionId>([
  "cases",
  "audit",
  "datasets",
  "system-status",
  "settings",
  "sovereign",
  "learning-admin",
  "intelligence-dashboard",
]);

export const ALL_NAV_SECTION_IDS = new Set<string>([
  "overview",
  "cases",
  "evidence",
  "processing",
  "timeline",
  "entities",
  "connections",
  "search",
  "reports",
  "audit",
  "datasets",
  ...ANOMALIES_TABS.map((t) => t.id),
  ...AI_INVESTIGATION_TABS.map((t) => t.id),
  ...SYSTEM_STATUS_TABS.map((t) => t.id),
]);

/** Returns which primary sidebar item stays highlighted for any section or child tab. */
export function getParentNavId(section: NavSectionId): ParentNavId {
  if (ANOMALIES_IDS.has(section)) return "anomalies";
  if (AI_IDS.has(section)) return "ai-investigation";
  if (SYSTEM_IDS.has(section)) return "system-status";
  return section as ParentNavId;
}

/** Returns the secondary tab bar config for the active section, or null if standalone. */
export function getSubNavForSection(
  section: NavSectionId
): { label: string; tabs: TabDefinition[] } | null {
  if (ANOMALIES_IDS.has(section)) {
    return { label: "Findings and adversarial checks", tabs: ANOMALIES_TABS };
  }
  if (AI_IDS.has(section)) {
    return { label: "AI investigation tools", tabs: AI_INVESTIGATION_TABS };
  }
  if (SYSTEM_IDS.has(section)) {
    return { label: "System status sections", tabs: SYSTEM_STATUS_TABS };
  }
  return null;
}

/** Plain-language explanations for backend scorer and split identifiers. */
export function explainLearningAlgorithm(algorithmLabel?: string, algorithmName?: string): string {
  const combined = `${algorithmLabel || ""} ${algorithmName || ""}`.toLowerCase();
  if (combined.includes("logistic") || combined.includes("linear")) {
    return "Uses a simple offline weighted formula trained on verified example pairs. It does not use reinforcement learning, does not change itself automatically, and never modifies language model weights.";
  }
  return "Uses fixed, repeatable rules to order which evidence is shown first. It does not use reinforcement learning and does not change itself automatically.";
}
