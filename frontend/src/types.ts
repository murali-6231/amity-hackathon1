export type SectionId =
  | "overview"
  | "cases"
  | "evidence"
  | "processing"
  | "ai-investigation"
  | "anomalies"
  | "justification"
  | "feedback"
  | "feedback-validation"
  | "disambiguation"
  | "adaptive-reasoning"
  | "intelligence-dashboard"
  | "audit"
  | "settings"
  | "timeline"
  | "entities"
  | "connections"
  | "search"
  | "reports"
  | "hypotheses"
  | "challenges"
  | "contradictions"
  | "shadow"
  | "crashtest"
  | "robustness"
  | "datasets"
  | "sovereign"
  | "learning-admin";

export interface CaseRecord {
  case_id: string;
  case_reference: string;
  title: string;
  description: string;
  lead_investigator: string;
  status: "active" | "archived";
  is_demo: boolean;
  created_at: string | null;
  updated_at: string | null;
  evidence_count: number;
  pending_analysis_count: number;
  event_count: number;
  entity_count: number;
  anomaly_count: number;
}

export interface EvidenceItem {
  evidence_id: string;
  case_id: string;
  original_filename: string;
  original_relative_path: string;
  safe_filename: string;
  file_size: number;
  sha256_hash: string;
  declared_extension: string;
  detected_mime: string;
  detected_format: string;
  magic_signature: string;
  extension_mismatch: boolean;
  status: string;
  extraction_method: string;
  extraction_confidence: number | null;
  extraction_summary: string;
  plain_summary: string;
  metadata: Record<string, unknown>;
  warnings: string[];
  limitations: string[];
  error_message: string | null;
  uploaded_by: string;
  uploaded_at: string | null;
  acquired_at?: string | null;
  analyzed_at: string | null;
  pre_hash_verified?: boolean;
  post_hash_verified?: boolean;
  last_accessed_at?: string | null;
  access_count?: number;
  is_duplicate_of: string | null;
  is_synthetic: boolean;
  processing_progress: number;
  processing_stage: string;
}

export interface VideoSampledFrame {
  frame_index: number;
  frame_file: string;
  frame_path?: string;
  offset_seconds: number;
  video_timestamp_seconds?: number;
  frame_size_bytes?: number;
  frame_sha256?: string;
  extraction_status?: string;
  duplicate_of_frame_index?: number;
  ocr_status?: "text_extracted" | "no_text_detected" | "ocr_failed" | "ocr_unavailable" | string;
  ocr_engine?: string | null;
  ocr_text?: string;
  ocr_confidence?: number | null;
  ocr_error?: string;
}

export interface TimelineEvent {
  event_id: string;
  case_id: string;
  source_evidence_id: string;
  source_filename?: string;
  source_file?: string;
  source_format?: string;
  timestamp_original: string | null;
  timestamp_normalized: string | null;
  timestamp_utc?: string | null;
  utc_offset?: string;
  timestamp: string | null;
  timezone_info: string;
  timestamp_precision: string;
  timestamp_certainty?: "exact_known_tz" | "exact_unknown_tz" | "date_only" | "approximate_or_inferred" | "conflicting" | "missing" | string;
  timestamp_source?: string;
  provenance?: string;
  is_filesystem_or_file_metadata?: boolean;
  represents_verified_incident_time?: boolean;
  timestamp_source_note?: string;
  supporting_excerpt?: string;
  verification_status?: string;
  is_conflicting?: boolean;
  ordering_ambiguous?: boolean;
  ordering_uncertainty_note?: string | null;
  is_duplicate_event?: boolean;
  duplicate_group_id?: string | null;
  uncertainty_reasons?: string[];
  event_type: string;
  description: string;
  entities: Array<{ entity_id: string; entity_type: string; label: string }>;
  entity_labels: string[];
  location: string | null;
  latitude: number | null;
  longitude: number | null;
  source_location: string;
  confidence: number | null;
  extraction_method: string;
  warnings: string[];
  is_missing_timestamp: boolean;
  is_uncertain?: boolean;
  is_synthetic: boolean;
}

export interface CustodyEvent {
  custody_id: number;
  event_action: string;
  actor: string;
  sha256_observed: string | null;
  integrity_matched: boolean | null;
  notes: string;
  created_at: string | null;
}

export interface EvidenceDetail extends EvidenceItem {
  extracted_text: string;
  related_events: TimelineEvent[];
  related_entities: Array<{ entity_id: string; entity_type: string; display_label: string; mention_count: number }>;
  analysis_history: Array<{ log_id: number; actor: string; action: string; details: Record<string, unknown>; created_at: string | null }>;
  custody_events?: CustodyEvent[];
}

export interface CaseSummary {
  case_id: string;
  title: string;
  case_reference: string;
  description: string;
  is_demo: boolean;
  counts: {
    files_total: number;
    files_pending: number;
    files_analysed: number;
    files_partial: number;
    files_attention: number;
    events_total: number;
    entities_total: number;
    connections_total: number;
    anomalies_total: number;
    high_priority_anomalies: number;
    needs_review: number;
    confirmed_anomalies?: number;
    rejected_anomalies?: number;
  };
  time_span: {
    earliest: string | null;
    latest: string | null;
    earliest_original?: string | null;
    latest_original?: string | null;
    earliest_tz?: string | null;
    latest_tz?: string | null;
  };
  cross_evidence_highlights: Array<{
    entity_id: string;
    entity_type: string;
    label: string;
    file_count: number;
    evidence_ids: string[];
    mention_count: number;
  }>;
  top_findings: Array<{
    finding_id: string;
    severity: string;
    verification_status?: AnomalyFinding["verification_status"];
    title: string;
    description: string;
    supporting_evidence_ids: string[];
  }>;
}

export interface EntityItem {
  entity_id: string;
  entity_type: string;
  display_label: string;
  mention_count: number;
  first_seen: string | null;
  last_seen: string | null;
  source_evidence_ids: string[];
}

export interface ResolutionProposal {
  proposal_id: string;
  entity_a_label: string;
  entity_b_label: string;
  entity_type: string;
  similarity_score: number;
  reason: string;
  status: "pending" | "confirmed_same" | "rejected_distinct";
  reviewed_by: string | null;
}

export interface GraphSupportingEvent {
  event_id: string;
  evidence_id: string;
  filename: string;
  source_location: string;
  timestamp: string | null;
  description: string;
}

export interface GraphPayload {
  nodes: Array<{ data: Record<string, unknown> }>;
  edges: Array<{ data: Record<string, unknown> }>;
  connections: Array<{
    edge_id: string;
    source_label: string;
    source_type: string;
    relationship: string;
    relationship_type?: string;
    target_label: string;
    target_type: string;
    origin: "direct" | "inferred";
    weight: number;
    confidence?: number | null;
    confidence_basis?: string;
    match_reason?: string;
    supporting_evidence_ids: string[];
    supporting_events?: GraphSupportingEvent[];
    first_seen?: string | null;
    last_seen?: string | null;
    description: string;
  }>;
  available_entity_types?: string[];
  available_relationship_types?: Array<{ value: string; label: string }>;
  available_evidence_sources?: Array<{ evidence_id: string; filename: string }>;
  stats: {
    node_count: number;
    edge_count: number;
    direct_count: number;
    inferred_count: number;
    hidden_cooccurrence_count?: number;
    connected_components: number;
  };
}

export interface AnomalyFinding {
  finding_id: string;
  case_id: string;
  category: string;
  severity: "Information" | "Low priority" | "Medium priority" | "High priority" | "Requires verification";
  title: string;
  description: string;
  supporting_evidence_ids: string[];
  relevant_timestamps: string[];
  detection_method: string;
  explanation: string;
  verification_status: "Requires verification" | "Confirmed" | "Rejected" | "Requires further examination";
  investigator_notes: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
}

export interface SearchResponse {
  query: string;
  total_hits: number;
  file_hits: Array<{
    evidence_id: string;
    filename: string;
    format: string;
    status: string;
    matches: Array<{ line: number; snippet: string }>;
    summary: string;
  }>;
  event_hits: Array<{
    event_id: string;
    evidence_id: string;
    filename: string;
    source_location: string;
    timestamp: string;
    description: string;
    location: string | null;
  }>;
  entity_hits: Array<{
    entity_id: string;
    entity_type: string;
    display_label: string;
    mention_count: number;
    source_evidence_ids: string[];
  }>;
  finding_hits: Array<{
    finding_id: string;
    title: string;
    severity: string;
    category: string;
    description: string;
    supporting_evidence_ids: string[];
  }>;
}

export interface ReportMeta {
  filename: string;
  format?: string;
  case_id: string;
  size_bytes: number;
  download_url: string;
  created_at: string;
  validated?: boolean;
  page_count?: number;
  content_sha256?: string;
  json_filename?: string;
  json_download_url?: string;
  json_size_bytes?: number;
}

export interface CaseReviewRecord {
  review_id: string;
  case_id: string;
  target_type: string;
  target_id: string;
  decision: string;
  notes: string;
  reviewer: string;
  previous_status: string | null;
  new_status: string | null;
  is_investigator_approved: boolean;
  created_at: string | null;
}

export interface HealthInfo {
  status: string;
  service: string;
  version: string;
  bind_host?: string;
  bind_port?: number;
  privacy_mode: string;
  database_mode?: "live" | "staging" | string;
  database_filename?: string;
  ai_provider?: string;
  ollama?: { available: boolean; enabled: boolean; reason: string; models?: string[] };
  optional_tools?: Record<string, { available: boolean; purpose: string; engine?: string | null; library_installed?: boolean; model_weights_ready?: boolean }>;
}

export interface AssistantQueryResponse {
  mode: string;
  active_intents?: string[];
  abstained?: boolean;
  abstention_reason?: string | null;
  facts: string[];
  directly_extracted_facts?: string[];
  deterministic_analytical_findings?: string[];
  ai_interpretation?: string;
  unverified_hypotheses?: string[];
  uncertainty_notes?: string[];
  interpretation: string;
  citations: Array<{ evidence_id: string; source_location: string; event_id?: string }>;
  citation_validation?: {
    cited_ids_valid: boolean;
    source_locations_valid?: boolean;
    invalid_source_locations?: Array<{ evidence_id: string; source_location: string }>;
    validated_evidence_ids: string[];
    rejected_references: string[];
    unsupported_claims: string[];
    grounded_claim_ratio: number;
    claim_evidence_map?: Array<{
      claim: string;
      cited_ids: string[];
      rejected_ids: string[];
      supported: boolean;
      reason: string;
    }>;
  };
  allegations_vs_verified?: {
    allegations: string[];
    verified_records: string[];
  };
  limitations?: string[];
  confidence_assessment?: ConfidenceAssessment | null;
  approach3_justification?: {
    decision_id: string | null;
    persisted: boolean;
    policy_version?: string;
    selected_evidence_ids?: string[];
    total_rejected_count?: number;
    abstained?: boolean;
    stance?: string;
    stance_label?: string;
    confidence_score?: number;
    epistemic_note?: string;
    unavailable_reason?: string;
  } | null;
}

export interface AuditLogEntry {
  log_id: number;
  case_id: string | null;
  evidence_id: string | null;
  actor: string;
  action: string;
  details: Record<string, unknown>;
  created_at: string | null;
}

export interface AuditLogsMeta {
  total: number;
  actions: string[];
  actors: string[];
}

export interface WorkspaceAIResponse {
  workspace: string;
  case_id: string;
  epistemic_class: string;
  mode: string;
  used_fallback: boolean;
  abstained: boolean;
  latency_ms: number;
  interpretation: string;
  structured_points: Record<string, unknown>;
  citations: Array<{ evidence_id: string; source_location: string }>;
  citation_validation: {
    cited_ids_valid: boolean;
    source_locations_valid?: boolean;
    invalid_source_locations?: Array<{ evidence_id: string; source_location: string }>;
    validated_evidence_ids: string[];
    rejected_references: string[];
    unsupported_claims: string[];
    grounded_claim_ratio: number;
    claim_evidence_map?: Array<{
      claim: string;
      cited_ids: string[];
      rejected_ids: string[];
      supported: boolean;
      reason: string;
    }>;
  };
  non_evidentiary_disclaimer: string;
  uncertainty_notes: string[];
}

export interface DatasetItem {
  dataset_id: string;
  name: string;
  publisher: string;
  category: string;
  source_url: string;
  dataset_type: "synthetic" | "real" | "mixed";
  formats: string[];
  size_label: string;
  licence_name: string;
  licence_url: string;
  attribution_required: boolean;
  commercial_permitted: string;
  training_permitted: string;
  privacy_risk: string;
  download_status: string;
  local_path: string | null;
  file_count: number;
  total_bytes: number;
  processing_status: string;
  extraction_summary: Record<string, unknown>;
  failed_files: Array<{ file: string; status: string; error: string }>;
  notes: string;
}

export interface DatasetDetail extends DatasetItem {
  sha256_manifest: Record<string, string>;
  files: Array<{
    file_id: string;
    relative_path: string;
    file_size: number;
    sha256_hash: string;
    is_duplicate_of: string | null;
    detected_format: string;
    processing_status: string;
    error_message: string | null;
    record_count: number;
  }>;
  audit_logs: Array<{ log_id: number; actor: string; action: string; details: Record<string, unknown>; created_at: string | null }>;
}

export interface SovereignAIStatus {
  hardware: {
    os_name: string;
    architecture: string;
    cpu_model: string;
    cpu_cores_logical: number;
    ram_total_gb: number;
    ram_available_gb: number;
    ram_used_pct: number;
    gpus: Array<{ name: string; vram_gb: number; driver: string }>;
    vram_max_gb: number;
    disk_total_gb: number;
    disk_free_gb: number;
    acceleration_tier: string;
  };
  providers: {
    active_provider_id: string;
    active_health: {
      provider_id: string;
      display_name: string;
      available: boolean;
      enabled: boolean;
      endpoint: string | null;
      active_model: string | null;
      model_version: string | null;
      licence: string | null;
      installed_models: string[];
      binary_installed: boolean;
      reason: string;
      errors: string[];
    };
    providers: Record<string, {
      provider_id: string;
      display_name: string;
      available: boolean;
      enabled: boolean;
      endpoint: string | null;
      active_model: string | null;
      licence: string | null;
      installed_models: string[];
      binary_installed: boolean;
      reason: string;
      errors: string[];
    }>;
    local_gguf_files: Array<{ filename: string; path: string; size_mb: number; sha256: string }>;
    sovereignty_policy: Record<string, boolean>;
  };
  recommended_models: Array<{
    id: string;
    family: string;
    quantization: string;
    parameters: string;
    licence: string;
    commercial_use: boolean;
    disk_size_gb: number;
    hardware_fit: string;
    hardware_note: string;
    purpose: string;
  }>;
  optional_tools: Record<string, { available: boolean; path: string | null; purpose: string; engine?: string | null; library_installed?: boolean; model_weights_ready?: boolean }>;
}

export interface AdvancedSynthSeedResult {
  case_id: string;
  dataset_id: string;
  dataset_dir: string;
  ground_truth_path: string;
  expected_entity_count: number;
  expected_min_events: number;
  dataset_file_count: number;
}

export interface GroundTruthCompareResult {
  case_id: string;
  ground_truth_path: string;
  files_expected: number;
  files_actual: number;
  entities_expected: number;
  entities_matched: number;
  entity_recall: number;
  cross_file_entities_count: number;
  events_expected_min: number;
  events_actual: number;
  anomalies_actual: number;
}

export interface BenchmarkRunRecord {
  run_id: string;
  suite_name: string;
  passed: boolean;
  duration_ms: number;
  metrics: Record<string, unknown>;
  created_at: string | null;
}

export interface TrainingPrepResponse {
  status: string;
  fine_tuning_started: boolean;
  approval_required_for_training: boolean;
  output_path: string;
  examples_count: number;
  categories_covered: string[];
  approved_datasets: string[];
  rejected_datasets: Array<{ dataset_id: string; reason: string }>;
  benchmark_separation_enforced: boolean;
}

export type EpistemicClass =
  | "EXTRACTED_FACT"
  | "DETERMINISTIC_FINDING"
  | "AI_INTERPRETATION"
  | "UNVERIFIED_HYPOTHESIS"
  | "SIMULATED_OUTCOME"
  | "INVESTIGATOR_APPROVED";

export interface V1EvidenceSummary {
  evidenceId: string;
  caseId: string;
  sourceType: string;
  sourceSystem: string;
  title: string;
  summary: string;
  hashSha256: string;
  reliabilityTier: "HIGH" | "MEDIUM" | "LOW" | "UNVERIFIED";
  corroboratedBy: string[];
  entityIds: string[];
  claimedTimestamp: string | null;
  timezoneNote: string;
  isComplete: boolean;
  missingFields: string[];
  epistemicClass: EpistemicClass | string;
  isSynthetic: boolean;
  collectedAt: string;
  status: string;
  fileSize: number;
  detectedFormat: string;
  warnings: string[];
  limitations: string[];
}

export interface V1CaseOverview {
  adapterMode: string;
  case: {
    caseId: string;
    title: string;
    summary: string;
    status: string;
    isSynthetic: boolean;
    syntheticNotice: string | null;
    leadInvestigator: string;
    createdAt: string;
    updatedAt: string;
    contractVersion: string;
  };
  counts: {
    evidence: number;
    entities: number;
    events: number;
    findings: number;
    hypotheses: number;
    challenges: number;
    contradictions: number;
    evidenceGaps: number;
    simulationsRun: number;
    reviewsRecorded: number;
  };
  findings: Array<{
    findingId: string;
    caseId: string;
    statement: string;
    title: string;
    category: string;
    severity: string;
    verificationStatus: string;
    sourceEvidenceIds: string[];
    requiredEntityIds: string[];
    dependentEventIds: string[];
    isSingleSource: boolean;
    independentCorroborationCount: number;
    epistemicClass: EpistemicClass | string;
    isSynthetic: boolean;
  }>;
  entities: Array<{
    entityId: string;
    caseId: string;
    entityType: string;
    label: string;
    aliases: string[];
    identityVerified: boolean;
    verificationStatus: string;
    linkedEntityIds: string[];
    supportingEvidenceIds: string[];
    graphConfidence: string;
    notes: string;
    isSynthetic: boolean;
  }>;
  timeline: Array<{
    eventId: string;
    caseId: string;
    title: string;
    description: string;
    timestamp: string;
    timezone: string;
    actorEntityId: string | null;
    targetEntityId: string | null;
    evidenceIds: string[];
    hasTimestampConflict: boolean;
    conflictingEventIds: string[];
    epistemicClass: EpistemicClass | string;
    isSynthetic: boolean;
  }>;
}

export interface V1HypothesisItem {
  hypothesisId: string;
  caseId: string;
  title: string;
  narrative: string;
  status: "ACTIVE" | "RETAINED" | "REJECTED" | "NEEDS_EVIDENCE" | string;
  rejectionReason: string | null;
  version: number;
  supportingEvidenceIds: string[];
  contradictingEvidenceIds: string[];
  supportingEvidence: V1EvidenceSummary[];
  contradictingEvidence: V1EvidenceSummary[];
  dependentFindingIds: string[];
  assumptions: string[];
  missingEvidence: string[];
  unresolvedQuestions: string[];
  distinguishingEvidenceNeeded: string[];
  confidence: number;
  assessmentLevel: string;
  assessmentMethodology: string;
  reviewedBy: string | null;
  reviewedAt: string | null;
  epistemicClass: EpistemicClass | string;
  isSynthetic: boolean;
}

export interface V1HypothesisArenaResponse {
  caseId: string;
  hypotheses: V1HypothesisItem[];
  sharedEvidence: Array<{ evidenceId: string; title: string; sharedByHypotheses: string[] }>;
  conflictingEvidence: Array<{ evidenceId: string; title: string; supports: string[]; contradicts: string[] }>;
  distinguishingEvidence: Array<{ hypothesisId: string; requirement: string }>;
  forcesSingleWinner: boolean;
}

export interface V1ChallengeItem {
  challengeId: string;
  caseId: string;
  challengeType: string;
  severity: string;
  title: string;
  description: string;
  alternativeExplanation: string;
  targetType: string;
  targetId: string;
  targetHypothesisIds: string[];
  associatedEvidenceIds: string[];
  associatedEvidence: V1EvidenceSummary[];
  affectedFindingIds: string[];
  recommendedVerification: string[];
  status: "OPEN" | "ACCEPTED" | "REJECTED" | "REQUIRES_VERIFICATION" | string;
  resolutionReason: string | null;
  reviewedBy?: string | null;
  reviewedAt?: string | null;
  epistemicClass: EpistemicClass | string;
  isSynthetic: boolean;
}

export interface V1DevilsAdvocateResponse {
  caseId: string;
  totalChallenges: number;
  byType: Record<string, number>;
  byStatus: Record<string, number>;
  challenges: V1ChallengeItem[];
}

export interface V1ContradictionSide {
  label: string;
  detail: string;
  evidenceIds: string[];
  evidence: V1EvidenceSummary[];
}

export interface V1ContradictionItem {
  contradictionId: string;
  caseId: string;
  category: string;
  severity: string;
  title: string;
  description: string;
  sideA: V1ContradictionSide;
  sideB: V1ContradictionSide;
  status: "UNRESOLVED" | "UNDER_REVIEW" | "RESOLVED" | "DISMISSED" | string;
  resolutionReason: string | null;
  reviewedBy?: string | null;
  reviewedAt?: string | null;
  isFormattingOnly: boolean;
  sourceType?: string;
  requiresHumanVerification?: boolean;
  epistemicClass: EpistemicClass | string;
  isSynthetic: boolean;
}

export interface V1ContradictionExplorerResponse {
  caseId: string;
  substantiveCount: number;
  formattingOnlyFilteredCount: number;
  contradictions: V1ContradictionItem[];
  filteredFormattingChecks: V1ContradictionItem[];
}

export interface V1EvidenceGapItem {
  gapId: string;
  caseId: string;
  gapType: string;
  importance: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | string;
  priorityRank: number;
  priorityScore: number;
  title: string;
  whyItMatters: string;
  nextVerification: string;
  affectedHypothesisIds: string[];
  relatedEvidenceIds: string[];
  relatedEvidence: V1EvidenceSummary[];
  status: string;
  notes?: string | null;
  reviewedBy?: string | null;
  reviewedAt?: string | null;
  isSynthetic: boolean;
}

export interface V1EvidenceShadowResponse {
  caseId: string;
  prioritizedGaps: V1EvidenceGapItem[];
  incompleteEvidence: V1EvidenceSummary[];
  unverifiedEntities: V1CaseOverview["entities"];
  weakGraphEntities: V1CaseOverview["entities"];
  summary: {
    totalGaps: number;
    criticalGaps: number;
    incompleteRecordsCount: number;
    unverifiedIdentitiesCount: number;
  };
}

export type V1SimulationType =
  | "SOURCE_REMOVAL"
  | "TIMESTAMP_UNCERTAINTY"
  | "IDENTITY_UNCERTAINTY"
  | "ALTERNATIVE_HYPOTHESIS_COMPARISON";

export interface V1SimulationScenario {
  scenarioId: string;
  caseId: string;
  simulationType: V1SimulationType | string;
  title: string;
  description: string;
  config: Record<string, unknown>;
  isSynthetic: boolean;
}

export interface V1SimulationRun {
  simulationId: string;
  caseId: string;
  simulationType: V1SimulationType | string;
  title: string;
  isHypothetical: boolean;
  isIsolated: boolean;
  originalStateModified: boolean;
  epistemicClass: "SIMULATED_OUTCOME" | string;
  reproducibilityHash: string;
  config: Record<string, unknown>;
  results: {
    disappearedFindings: Array<{ statement: string }>;
    survivingFindings: Array<{ statement: string }>;
    newlyTriggeredFindings: Array<{ statement: string }>;
    affectedHypotheses: Array<{
      hypothesis_id: string;
      title: string;
      baseline_confidence: number;
      simulated_confidence: number;
      delta: number;
      impact_label: string;
    }>;
    robustnessMetrics: {
      affected_findings_count?: number;
      independently_corroborated_findings_count?: number;
      single_source_dependencies_count?: number;
      hypotheses_weakened_count?: number;
      findings_surviving_uncertainty_count?: number;
      source_removal_change_rate?: number;
    };
    baselineCounts: Record<string, number>;
    simulatedCounts: Record<string, number>;
    originalTimeline?: Array<{ eventId: string; title: string; timestamp: string | null; rank: number }>;
    simulatedTimeline?: Array<{
      eventId: string;
      title: string;
      originalTimestamp: string | null;
      simulatedTimestamp: string | null;
      deltaMinutes: number;
      boundNote: string | null;
      originalRank: number | null;
      simulatedRank: number;
    }>;
    reorderedEvents?: Array<{
      eventId: string;
      title: string;
      originalTimestamp: string | null;
      simulatedTimestamp: string | null;
      deltaMinutes: number;
      originalRank: number | null;
      simulatedRank: number;
    }>;
  };
  disclaimer: string;
  createdAt: string;
  isSynthetic: boolean;
}

export interface V1RobustnessReport {
  reportId: string;
  caseId: string;
  generatedAt: string;
  isSynthetic: boolean;
  hasUniversalTruthScore: boolean;
  universalTruthScoreNote: string;
  summaryMetrics: {
    totalFindings: number;
    independentlyCorroboratedFindingsCount: number;
    singleSourceFindingsCount: number;
    zeroSourceFindingsCount?: number;
    corroborationCoverageRatio: number;
    unresolvedContradictionsCount: number;
    openChallengesCount: number;
    evidenceGapsCount: number;
    recordedSimulationsCount: number;
  };
  metricMethodology: {
    formula: string;
    assumptions: string[];
    limitations: string[];
  };
  singleSourceDependencies: Array<{
    findingId: string;
    statement: string;
    soleEvidenceIds: string[];
  }>;
  zeroSourceFindings?: Array<{
    findingId: string;
    statement: string;
    category: string;
  }>;
  independentCorroboration: Array<{
    findingId: string;
    statement: string;
    corroborationCount: number;
    sourceEvidenceIds: string[];
  }>;
  sourceSensitivity: Array<{
    evidenceId: string;
    title: string;
    disappearedCount: number;
    disappearedFindingIds: string[];
    weakenedCount: number;
    survivingCount: number;
  }>;
  hypothesesAffectedByUncertainty: Array<{
    hypothesisId: string;
    title: string;
    status: string;
    openChallengesCount: number;
    evidenceGapsCount: number;
    missingEvidenceCount: number;
  }>;
  contradictionsInfluencingConclusions: Array<{
    contradictionId: string;
    category: string;
    title: string;
    status: string;
  }>;
  evidenceGapsAffectingReliability: Array<{
    gapId: string;
    importance: string;
    title: string;
    affectedHypothesisIds: string[];
  }>;
  recentSimulations: Array<{
    simulationId: string;
    simulationType: string;
    title: string;
    reproducibilityHash: string;
    createdAt: string | null;
  }>;
}

export interface V1ReviewRecord {
  reviewId: string;
  caseId: string;
  targetType: string;
  targetId: string;
  action: string;
  comment: string;
  reason: string | null;
  reviewer: string;
  epistemicClass: string;
  createdAt: string;
  isSynthetic: boolean;
}

export interface V1AuditLogEntry {
  logId: string;
  caseId: string | null;
  actor: string;
  eventType: string;
  targetId: string | null;
  summary: string;
  metadata: Record<string, unknown>;
  timestamp: string;
  isSynthetic: boolean;
}

export interface V1AuditResponse {
  caseId: string;
  reviews: V1ReviewRecord[];
  auditLogs: V1AuditLogEntry[];
}

export interface SelectedEvidenceCard {
  evidence_id: string;
  original_filename: string;
  evidence_type: string;
  evidence_status: string;
  sha256_hash: string;
  pre_hash_verified: boolean;
  post_hash_verified: boolean;
  source_device_or_record: string;
  associated_case_id: string;
  relevant_timestamp: string;
  extracted_information: string;
  related_entities: Array<{ entity_id: string; entity_type: string; label: string }>;
  relevant_events: Array<{
    event_id: string;
    timestamp: string | null;
    timezone_info: string;
    source_location: string;
    description: string;
  }>;
  supporting_findings: Array<{ finding_id: string; severity: string; title: string; status: string }>;
  exact_source_reference: string;
  reason_for_selection: string;
  relevance_to_investigation: number;
  relevance_score: number;
  integrity_verification_status: string;
  source_integrity_vs_truthfulness_note: string;
  corroborating_evidence: string[];
  contradictory_evidence: Array<{
    contradiction_id: string;
    title: string;
    is_formatting_or_tz_only: boolean;
    other_evidence_ids: string[];
  }>;
  confidence_and_uncertainty: string;
  epistemic_classification: string;
}

export interface RejectedEvidenceCard {
  evidence_id: string;
  original_filename: string;
  evidence_type: string;
  evidence_status: string;
  reason_not_selected: string;
  rejection_category: string;
  conflicts_with_other_sources: string[];
  what_would_make_relevant: string;
  score: number;
  epistemic_note: string;
}

export interface ConfidenceAssessment {
  confidence_score: number;
  stance: "sufficient_support" | "partial_support" | "conflicting_evidence" | "insufficient_evidence" | "further_investigation_required" | string;
  stance_label: string;
  abstained: boolean;
  source_integrity_score: number;
  content_truthfulness_note: string;
  factors: Record<string, number>;
  uncertainty_reasons: string[];
}

export interface EvidenceSelectionDecision {
  decision_id: string;
  case_id: string;
  task_type: "evidence_selection" | "report_generation" | string;
  query_or_task: string;
  policy_version: string;
  selected_evidence: SelectedEvidenceCard[];
  rejected_alternatives: RejectedEvidenceCard[];
  total_rejected_count?: number;
  rejected_truncated?: boolean;
  ai_citation_validation?: {
    cited_ids_valid: boolean;
    rejected_references: string[];
    sanitized: boolean;
  };
  initial_snapshot?: {
    decision_id?: string;
    case_id?: string;
    policy_version?: string;
    selected_evidence_ids?: string[];
    rejected_evidence_ids?: string[];
    total_rejected_count?: number;
    summary_explanation?: string;
    confidence_assessment?: ConfidenceAssessment;
    captured_at?: string;
  };
  has_been_revised?: boolean;
  epistemic_separation: {
    directly_extracted_facts?: string[];
    deterministic_analytical_findings?: string[];
    ai_interpretations?: string[];
    unverified_hypotheses?: string[];
  };
  confidence_assessment: ConfidenceAssessment;
  summary_explanation: string;
  iteration_count: number;
  reasoning_loops: number;
  completion_status: string;
  abstention_reason?: string | null;
  created_by: string;
  created_at: string | null;
  updated_at?: string | null;
}

export interface CorrectionIterationRecord {
  iteration_id: string;
  decision_id: string;
  case_id: string;
  task_type: string;
  feedback_id: string | null;
  iteration_number: number;
  workflow_stage?: string;
  is_initial_pass: boolean;
  counts_as_correction_loop: boolean;
  trigger_reason: string;
  identified_gap: string;
  reconsidered_evidence: string[];
  what_changed: string;
  why_better_supported: string;
  selected_evidence_after: string[];
  previous_conclusion?: {
    selected_evidence_ids?: string[];
    summary_explanation?: string;
    confidence_assessment?: ConfidenceAssessment;
  };
  revised_conclusion?: {
    selected_evidence_ids?: string[];
    summary_explanation?: string;
    confidence_assessment?: ConfidenceAssessment;
  };
  validation_passed: boolean;
  escalated_human_review: boolean;
  stopped_reason: string;
  created_at: string | null;
}

export interface CandidateCaseState {
  case_id: string;
  title: string;
  case_status: string;
  step_score: number;
  cumulative_score: number;
  tier1_explicit: number;
  tier2_entities: number;
  tier3_temporal: number;
  tier4_semantic: number;
  matched_tokens: string[];
  matched_entities: string[];
  shared_entities: string[];
  supporting_signals: string[];
  conflicting_signals: string[];
  plausible: boolean;
  excluded_by_evidence: boolean;
}

export interface FeedbackEntryRecord {
  feedback_id: string;
  context_id: string;
  sequence_number: number;
  decision_id: string | null;
  ui_case_id: string | null;
  submitted_case_id: string | null;
  associated_case_id: string | null;
  multi_case_ids?: string[];
  feedback_text: string;
  proposed_correction_text?: string;
  original_conclusion_snapshot?: {
    decision_id?: string;
    case_id?: string;
    policy_version?: string;
    selected_evidence_ids?: string[];
    rejected_evidence_ids?: string[];
    summary_explanation?: string;
    confidence_score?: number | null;
    stance?: string | null;
    stance_label?: string | null;
    abstained?: boolean;
    captured_at?: string;
  };
  feedback_category: string;
  referenced_evidence: Array<{ evidence_id: string; source_location?: string; note?: string }>;
  expected_selected_evidence_ids: string[];
  status: string;
  validation_outcome: "ACCEPTED" | "NEEDS_CLARIFICATION" | "REJECTED" | "QUARANTINED_FOR_REVIEW" | string;
  validation_report: {
    outcome: string;
    status: string;
    target_case_id: string | null;
    scoped_case_ids?: string[];
    override_applied?: boolean;
    override_reason?: string;
    prior_outcome?: string;
    dimensions: Record<string, Record<string, unknown>>;
    clarification_questions: string[];
  };
  validation_override_reason?: string | null;
  candidate_cases_before: CandidateCaseState[];
  candidate_cases_after: CandidateCaseState[];
  context_decision: string;
  supporting_reasons: string[];
  context_changes: string[];
  investigator_clarification: string | null;
  clarified_by: string | null;
  clarified_at: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  case_deleted?: boolean;
  case_deleted_at?: string | null;
  deleted_case_id?: string | null;
  submitted_by: string;
  created_at: string | null;
}

export interface FeedbackContextSession {
  context_id: string;
  ui_active_case_id: string | null;
  confirmed_case_id: string | null;
  context_state: "AMBIGUOUS" | "PROVISIONALLY_IDENTIFIED" | "CONFIRMED" | "CONTEXT_CONFLICT" | "MULTI_CASE" | "QUARANTINED" | string;
  candidate_cases: CandidateCaseState[];
  explicit_multi_case_ids: string[];
  clarification_prompt: string;
  status_reason: string;
  sequence_count: number;
  case_deleted?: boolean;
  case_deleted_at?: string | null;
  deleted_case_ids?: string[];
  entries: FeedbackEntryRecord[];
  created_at: string | null;
  updated_at: string | null;
}

export interface FeedbackStatusEventItem {
  event_id: number;
  feedback_id: string;
  from_status: string | null;
  to_status: string;
  validation_outcome: string | null;
  actor: string;
  reason: string;
  details: Record<string, unknown>;
  created_at: string | null;
}

export interface LearningDashboardMetrics {
  has_data: boolean;
  scope_case_id: string | null;
  overall_avg_reasoning_loops: number | null;
  evidence_selection_avg_loops: number | null;
  report_generation_avg_loops: number | null;
  completed_tasks_total: number;
  evidence_selection_tasks_completed: number;
  report_generation_tasks_completed: number;
  total_genuine_correction_loops?: number;
  escalated_human_review_count?: number;
  escalated_iterations_count?: number;
  no_op_prevented_count?: number;
  case_wise_averages: Array<{
    case_id: string;
    case_title: string;
    completed_tasks: number;
    evidence_selection_tasks: number;
    report_generation_tasks: number;
    avg_reasoning_loops: number;
    evidence_selection_avg_loops: number | null;
    report_generation_avg_loops: number | null;
  }>;
  trend_over_time: Array<{
    date: string;
    task_count: number;
    avg_loops: number;
    evidence_selection_avg: number | null;
    report_generation_avg: number | null;
  }>;
  validated_learning_progress: {
    accepted_feedback_count: number;
    incorporated_feedback_count?: number;
    verified_learning_records_count: number;
    dataset_splits?: { train: number; validation: number; held_out_test: number };
    split_leakage_detected?: boolean;
    active_policy_version: string;
    active_algorithm: string;
    active_algorithm_label?: string;
    genuine_rl_implemented?: boolean;
    policy_versions_count: number;
    cross_case_learning_enabled: boolean;
  };
  dashboard_metrics?: {
    cases: { total: number; active: number; archived: number; demo: number; real: number };
    evidence_and_processing: {
      total: number;
      by_status: Record<string, number>;
      hash_verified_both: number;
      hash_unverified: number;
      duplicates_flagged: number;
      total_bytes: number;
    };
    anomalies_and_reviews: {
      total: number;
      reviewed: number;
      pending_review: number;
      confirmed: number;
      rejected: number;
      requires_further_exam: number;
      by_severity: Record<string, number>;
      by_status: Record<string, number>;
      investigator_reviews_total: number;
    };
    feedback_submissions: {
      total: number;
      by_status: Record<string, number>;
      by_category: Record<string, number>;
      multi_case_count: number;
      incorporated_count: number;
      override_count: number;
    };
    feedback_validation_outcomes: {
      total_evaluated: number;
      accepted: number;
      needs_clarification: number;
      rejected: number;
      quarantined_for_review: number;
      by_outcome: Record<string, number>;
    };
    justification_quality: {
      available: boolean;
      decisions_total: number;
      evidence_selection_decisions: number;
      avg_selected_evidence: number | null;
      avg_rejected_alternatives: number | null;
      citation_validity_rate: number | null;
      provenance_completeness_avg: number | null;
      epistemic_separation_coverage: number | null;
      revised_decisions_count: number;
    };
    reasoning_iterations: {
      completed_tasks_total: number;
      total_genuine_correction_loops: number;
      overall_avg_reasoning_loops: number | null;
      evidence_selection_avg_loops: number | null;
      report_generation_avg_loops: number | null;
      escalated_human_review_count: number;
      no_op_prevented_count: number;
    };
    confidence_and_abstention: {
      available: boolean;
      assessed_decisions: number;
      avg_confidence: number | null;
      min_confidence: number | null;
      max_confidence: number | null;
      abstained_count: number;
      abstention_rate: number | null;
      stance_distribution: Record<string, number>;
    };
    verified_corrections_incorporated: {
      verified_learning_records_count: number;
      incorporated_feedback_count: number;
      dataset_splits: { train: number; validation: number; held_out_test: number };
      split_leakage_detected: boolean;
    };
    baseline_vs_improved: {
      available: boolean;
      status: string;
      message: string;
      comparison_id: string | null;
      baseline_policy_version: string;
      candidate_policy_version: string | null;
      heldout_case_ids: string[];
      baseline_metrics: Record<string, number | string | null | string[] | Record<string, string>> | null;
      candidate_metrics: Record<string, number | string | null | string[] | Record<string, string>> | null;
      deltas: Record<string, number | null> | null;
      ground_truth_status: string | null;
      unmeasured_metrics: string[];
      regression_detected: boolean | null;
      promotion_decision: string | null;
      created_at: string | null;
    };
  };
  metric_methodology_note: string;
}

export interface ValidatedLearningMemoryItem {
  learning_id: string;
  source_case_id: string;
  feedback_id: string | null;
  decision_id: string | null;
  task_type: string;
  evidence_types: string[];
  original_selection: string[];
  original_justification: string;
  investigator_feedback_summary: string;
  feedback_validation_result: string;
  corrected_selection: string[];
  abstracted_pattern: Record<string, unknown>;
  cross_case_transferable: boolean;
  validation_result: string;
  dataset_split: string;
  policy_version: string;
  provenance_hash: string;
  created_at: string | null;
}

export interface LearningPolicyVersionItem {
  policy_version: string;
  algorithm_name: string;
  algorithm_label?: string;
  genuine_rl_implemented?: boolean;
  dataset_version: string;
  train_record_count: number;
  validation_record_count: number;
  heldout_test_record_count: number;
  is_active: boolean;
  status: string;
  feature_weights: Record<string, number>;
  training_metrics: Record<string, unknown>;
  eval_metrics: Record<string, number | string | null | string[] | Record<string, string>>;
  notes: string;
  created_by: string;
  created_at: string | null;
  promoted_at: string | null;
}

export interface PolicyBenchmarkComparisonItem {
  comparison_id: string;
  baseline_policy_version: string;
  candidate_policy_version: string;
  heldout_case_ids: string[];
  baseline_metrics: Record<string, number | string | null | string[] | Record<string, string>>;
  candidate_metrics: Record<string, number | string | null | string[] | Record<string, string>>;
  deltas: Record<string, number | null>;
  regression_detected: boolean;
  promotion_decision: string;
  summary: string;
  created_by: string;
  created_at: string | null;
}
