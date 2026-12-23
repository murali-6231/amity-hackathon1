import type {
  AdvancedSynthSeedResult,
  AnomalyFinding,
  AssistantQueryResponse,
  AuditLogEntry,
  AuditLogsMeta,
  BenchmarkRunRecord,
  CaseRecord,
  CaseReviewRecord,
  CaseSummary,
  CorrectionIterationRecord,
  DatasetDetail,
  DatasetItem,
  EntityItem,
  EvidenceDetail,
  EvidenceItem,
  EvidenceSelectionDecision,
  FeedbackContextSession,
  FeedbackEntryRecord,
  FeedbackStatusEventItem,
  GraphPayload,
  GroundTruthCompareResult,
  HealthInfo,
  LearningDashboardMetrics,
  LearningPolicyVersionItem,
  PolicyBenchmarkComparisonItem,
  ReportMeta,
  ResolutionProposal,
  SearchResponse,
  SovereignAIStatus,
  TimelineEvent,
  TrainingPrepResponse,
  V1AuditResponse,
  V1CaseOverview,
  V1ChallengeItem,
  V1ContradictionExplorerResponse,
  V1ContradictionItem,
  V1DevilsAdvocateResponse,
  V1EvidenceShadowResponse,
  V1HypothesisArenaResponse,
  V1HypothesisItem,
  V1ReviewRecord,
  V1RobustnessReport,
  V1SimulationRun,
  V1SimulationScenario,
  ValidatedLearningMemoryItem,
  WorkspaceAIResponse,
} from "./types";

function getLocalAuthToken(): string | null {
  return typeof window !== "undefined" ? window.localStorage.getItem("caseweave_local_token") : null;
}

function buildHeaders(init: RequestInit): Headers {
  const headers = new Headers(init.headers || {});
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const token = getLocalAuthToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return headers;
}

function parseErrorText(txt: string, status: number): string {
  if (!txt) return `Request failed (${status})`;
  try {
    const data = JSON.parse(txt) as Record<string, unknown>;
    return String(data.message || data.error || data.detail || `Request failed (${status})`);
  } catch {
    return txt;
  }
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || "GET").toUpperCase();
  const cacheMode = init.cache ?? (method === "GET" ? "no-store" : undefined);
  const resp = await fetch(path, { ...init, ...(cacheMode ? { cache: cacheMode } : {}), headers: buildHeaders(init) });
  const txt = await resp.text();
  if (!resp.ok) {
    throw new Error(parseErrorText(txt, resp.status));
  }
  return (txt ? JSON.parse(txt) : {}) as unknown as T;
}

async function reqText(path: string, init: RequestInit = {}): Promise<string> {
  const method = (init.method || "GET").toUpperCase();
  const cacheMode = init.cache ?? (method === "GET" ? "no-store" : undefined);
  const resp = await fetch(path, { ...init, ...(cacheMode ? { cache: cacheMode } : {}), headers: buildHeaders(init) });
  const txt = await resp.text();
  if (!resp.ok) {
    throw new Error(parseErrorText(txt, resp.status));
  }
  return txt;
}

export const api = {
  getHealth: () => req<HealthInfo>("/api/health"),
  listCases: () => req<CaseRecord[]>("/api/cases"),
  createCase: (payload: { title: string; case_reference?: string; description?: string }) =>
    req<CaseRecord>("/api/cases", { method: "POST", body: JSON.stringify(payload) }),
  updateCase: (
    caseId: string,
    payload: { title?: string; case_reference?: string; description?: string; lead_investigator?: string; status?: "active" | "archived" }
  ) =>
    req<CaseRecord>(`/api/cases/${encodeURIComponent(caseId)}`, { method: "PATCH", body: JSON.stringify(payload) }),
  deleteCase: (caseId: string) => req<{ status: string }>(`/api/cases/${encodeURIComponent(caseId)}`, { method: "DELETE" }),
  seedDemoCase: () => req<CaseRecord>("/api/demo/seed", { method: "POST" }),

  getSummary: (caseId: string) => req<CaseSummary>(`/api/cases/${encodeURIComponent(caseId)}/summary`),
  listEvidence: (caseId: string) => req<EvidenceItem[]>(`/api/cases/${encodeURIComponent(caseId)}/evidence`),
  getEvidenceDetail: (evidenceId: string) => req<EvidenceDetail>(`/api/evidence/${encodeURIComponent(evidenceId)}`),
  getVideoFrameUrl: (evidenceId: string, frameFile: string) =>
    `/api/evidence/${encodeURIComponent(evidenceId)}/frames/${encodeURIComponent(frameFile)}`,
  verifyHash: (evidenceId: string) =>
    req<{ matches: boolean; recorded_hash: string; current_hash: string | null; warning: string | null; legal_note: string }>(
      `/api/evidence/${encodeURIComponent(evidenceId)}/verify-hash`,
      { method: "POST" }
    ),

  uploadFilesWithProgress: (
    caseId: string,
    files: File[],
    autoAnalyze: boolean,
    onProgress: (pct: number) => void
  ): Promise<{ uploaded: EvidenceItem[]; errors: Array<{ filename: string; error: string }>; queued_jobs: string[] }> =>
    new Promise((resolve, reject) => {
      const fd = new FormData();
      files.forEach((f) => {
        const rel = (f as File & { webkitRelativePath?: string }).webkitRelativePath;
        fd.append("files", f, rel || f.name);
      });
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `/api/cases/${encodeURIComponent(caseId)}/evidence/upload?auto_analyze=${autoAnalyze ? "true" : "false"}`);
      const token = getLocalAuthToken();
      if (token) {
        xhr.setRequestHeader("Authorization", `Bearer ${token}`);
      }
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable) onProgress(Math.round((ev.loaded / ev.total) * 100));
      };
      xhr.onload = () => {
        try {
          const json = JSON.parse(xhr.responseText || "{}");
          if (xhr.status >= 200 && xhr.status < 300) resolve(json);
          else reject(new Error(json.message || `Upload failed (${xhr.status})`));
        } catch {
          reject(new Error(`Upload failed (${xhr.status})`));
        }
      };
      xhr.onerror = () => reject(new Error("Could not reach the local CASEWEAVE backend on port 8001."));
      xhr.send(fd);
    }),

  analyzePending: (caseId: string) =>
    req<{ status: string; jobs?: string[] }>(`/api/cases/${encodeURIComponent(caseId)}/analyze-pending`, { method: "POST" }),
  analyzeAll: (caseId: string) =>
    req<{ status: string; jobs?: string[] }>(`/api/cases/${encodeURIComponent(caseId)}/analyze`, { method: "POST" }),
  analyzeSingleEvidence: (evidenceId: string) =>
    req<EvidenceItem>(`/api/evidence/${encodeURIComponent(evidenceId)}/analyze`, { method: "POST" }),
  getEvidenceCustody: (evidenceId: string) =>
    req<{
      evidence_id: string;
      original_filename: string;
      sha256_hash: string;
      acquired_at: string | null;
      uploaded_at: string | null;
      analyzed_at: string | null;
      pre_hash_verified: boolean;
      post_hash_verified: boolean;
      last_accessed_at: string | null;
      access_count: number;
      legal_note: string;
      events: Array<{
        custody_id: number;
        event_action: string;
        actor: string;
        sha256_observed: string | null;
        integrity_matched: boolean | null;
        notes: string;
        created_at: string | null;
      }>;
    }>(`/api/evidence/${encodeURIComponent(evidenceId)}/custody`),
  listJobs: (caseId: string) =>
    req<Array<{ job_id: string; evidence_id: string | null; status: string; progress: number; message: string; started_at?: string | null; finished_at?: string | null }>>(
      `/api/cases/${encodeURIComponent(caseId)}/jobs`
    ),

  getTimeline: (caseId: string, params: { search?: string; evidence_type?: string; uncertain_only?: boolean } = {}) => {
    const qs = new URLSearchParams();
    if (params.search) qs.set("search", params.search);
    if (params.evidence_type && params.evidence_type !== "all") qs.set("evidence_type", params.evidence_type);
    if (params.uncertain_only) qs.set("uncertain_only", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return req<{ events: TimelineEvent[]; total: number; missing_timestamp_count: number; uncertain_count: number; available_formats: string[] }>(
      `/api/cases/${encodeURIComponent(caseId)}/timeline${suffix}`
    );
  },

  getEntities: (caseId: string, entityType = "all") => {
    const suffix = entityType !== "all" ? `?entity_type=${encodeURIComponent(entityType)}` : "";
    return req<{ entities: EntityItem[]; resolution_proposals: ResolutionProposal[] }>(
      `/api/cases/${encodeURIComponent(caseId)}/entities${suffix}`
    );
  },

  reviewProposal: (caseId: string, proposalId: string, status: "confirmed_same" | "rejected_distinct") =>
    req(`/api/cases/${encodeURIComponent(caseId)}/entities/proposals/${encodeURIComponent(proposalId)}/review`, {
      method: "POST",
      body: JSON.stringify({ status, notes: "Reviewed in People & Entities" }),
    }),

  getGraph: (
    caseId: string,
    params: {
      include_evidence?: boolean;
      origin?: string;
      entity_type?: string;
      relationship_type?: string;
      evidence_id?: string;
      include_cooccurrence?: boolean;
      search?: string;
    } = {}
  ) => {
    const qs = new URLSearchParams();
    if (params.include_evidence !== undefined) qs.set("include_evidence", String(params.include_evidence));
    if (params.origin && params.origin !== "all") qs.set("origin", params.origin);
    if (params.entity_type && params.entity_type !== "all") qs.set("entity_type", params.entity_type);
    if (params.relationship_type && params.relationship_type !== "all") qs.set("relationship_type", params.relationship_type);
    if (params.evidence_id && params.evidence_id !== "all") qs.set("evidence_id", params.evidence_id);
    if (params.include_cooccurrence !== undefined) qs.set("include_cooccurrence", String(params.include_cooccurrence));
    if (params.search) qs.set("search", params.search);
    return req<GraphPayload>(`/api/cases/${encodeURIComponent(caseId)}/graph?${qs.toString()}`);
  },

  listAnomalies: (caseId: string, severity = "all", verificationStatus = "all", category = "all") => {
    const qs = new URLSearchParams();
    if (severity !== "all") qs.set("severity", severity);
    if (verificationStatus !== "all") qs.set("verification_status", verificationStatus);
    if (category !== "all") qs.set("category", category);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return req<AnomalyFinding[]>(`/api/cases/${encodeURIComponent(caseId)}/anomalies${suffix}`);
  },
  detectAnomalies: (caseId: string) =>
    req<AnomalyFinding[]>(`/api/cases/${encodeURIComponent(caseId)}/anomalies/detect`, { method: "POST" }),
  reviewAnomaly: (
    caseId: string,
    findingId: string,
    status: AnomalyFinding["verification_status"],
    notes: string,
    expectedStatus?: AnomalyFinding["verification_status"],
    expectedReviewedAt?: string | null
  ) =>
    req<AnomalyFinding>(
      `/api/cases/${encodeURIComponent(caseId)}/anomalies/${encodeURIComponent(findingId)}/review`,
      {
        method: "POST",
        body: JSON.stringify({
          case_id: caseId,
          verification_status: status,
          investigator_notes: notes,
          expected_status: expectedStatus ?? null,
          expected_reviewed_at: expectedReviewedAt ?? null,
        }),
      }
    ),
  listCaseReviews: (caseId: string, targetType?: string, targetId?: string) => {
    const qs = new URLSearchParams();
    if (targetType && targetType !== "all") qs.set("target_type", targetType);
    if (targetId) qs.set("target_id", targetId);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return req<CaseReviewRecord[]>(`/api/cases/${encodeURIComponent(caseId)}/reviews${suffix}`);
  },
  createCaseReview: (
    caseId: string,
    payload: {
      target_type: "ai_interpretation" | "finding" | "hypothesis" | "challenge" | "contradiction" | "evidence_gap" | "entity_proposal";
      target_id: string;
      decision: "approved" | "rejected" | "requires_verification" | "comment";
      notes: string;
      reviewer?: string;
    }
  ) =>
    req<CaseReviewRecord>(`/api/cases/${encodeURIComponent(caseId)}/reviews`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  searchCase: (caseId: string, q: string) =>
    req<SearchResponse>(`/api/cases/${encodeURIComponent(caseId)}/search?q=${encodeURIComponent(q)}`),

  queryAssistant: (caseId: string, question: string, persistJustification = false) =>
    req<AssistantQueryResponse>(
      `/api/cases/${encodeURIComponent(caseId)}/assistant/query`,
      { method: "POST", body: JSON.stringify({ question, persist_justification: persistJustification }) }
    ),
  interpretWorkspaceAI: (
    caseId: string,
    workspace: "hypothesis_arena" | "devils_advocate" | "contradictions" | "evidence_shadow" | "crash_test" | "robustness",
    payload: { simulation_id?: string; focus_question?: string } = {}
  ) =>
    req<WorkspaceAIResponse>(
      `/api/cases/${encodeURIComponent(caseId)}/workspaces/${encodeURIComponent(workspace)}/ai-interpret`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  generateReport: (caseId: string, format: "pdf" | "json" | "both" = "pdf") =>
    req<ReportMeta>(`/api/cases/${encodeURIComponent(caseId)}/reports/generate?format=${encodeURIComponent(format)}`, { method: "POST" }),
  listReports: (caseId: string) => req<ReportMeta[]>(`/api/cases/${encodeURIComponent(caseId)}/reports`),
  downloadReportBlob: async (downloadUrl: string, filename: string): Promise<{ size: number; contentType: string }> => {
    const resp = await fetch(downloadUrl, { headers: buildHeaders({}) });
    if (!resp.ok) {
      const txt = await resp.text().catch(() => "");
      throw new Error(parseErrorText(txt, resp.status));
    }
    const blob = await resp.blob();
    if (blob.size <= 0) {
      throw new Error(`Downloaded report '${filename}' is empty (0 bytes).`);
    }
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    return { size: blob.size, contentType: blob.type || "application/octet-stream" };
  },
  listAuditLogs: (
    params?:
      | string
      | {
          case_id?: string;
          evidence_id?: string;
          action?: string;
          actor?: string;
          since?: string;
          until?: string;
          limit?: number;
          offset?: number;
        }
  ) => {
    const qs = new URLSearchParams();
    if (typeof params === "string") {
      if (params) qs.set("case_id", params);
    } else if (params) {
      if (params.case_id && params.case_id !== "all") qs.set("case_id", params.case_id);
      if (params.evidence_id && params.evidence_id !== "all") qs.set("evidence_id", params.evidence_id);
      if (params.action && params.action !== "all") qs.set("action", params.action);
      if (params.actor && params.actor !== "all") qs.set("actor", params.actor);
      if (params.since) qs.set("since", params.since);
      if (params.until) qs.set("until", params.until);
      if (typeof params.limit === "number") qs.set("limit", String(params.limit));
      if (typeof params.offset === "number") qs.set("offset", String(params.offset));
    }
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return req<AuditLogEntry[]>(`/api/audit-logs${suffix}`);
  },

  getAuditLogsMeta: (caseId?: string) =>
    req<AuditLogsMeta>(caseId && caseId !== "all" ? `/api/audit-logs/meta?case_id=${encodeURIComponent(caseId)}` : "/api/audit-logs/meta"),

  getSovereignAIStatus: () => req<SovereignAIStatus>("/api/ai/status"),
  getSettings: () => req<Record<string, unknown>>("/api/settings"),
  updateSettings: (patch: Record<string, unknown>) =>
    req<Record<string, unknown>>("/api/settings", { method: "PATCH", body: JSON.stringify(patch) }),

  listDatasetCategories: () => req<string[]>("/api/datasets/categories"),
  listDatasets: (params: { category?: string; training_permitted?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.category && params.category !== "all") qs.set("category", params.category);
    if (params.training_permitted && params.training_permitted !== "all") qs.set("training_permitted", params.training_permitted);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return req<DatasetItem[]>(`/api/datasets${suffix}`);
  },
  getDatasetDetail: (datasetId: string) => req<DatasetDetail>(`/api/datasets/${encodeURIComponent(datasetId)}`),
  registerDataset: (payload: Record<string, unknown>) =>
    req<DatasetItem>("/api/datasets", { method: "POST", body: JSON.stringify(payload) }),
  importLocalDataset: (datasetId: string, local_path: string, max_files = 200) =>
    req<DatasetDetail>(`/api/datasets/${encodeURIComponent(datasetId)}/import-local`, {
      method: "POST",
      body: JSON.stringify({ local_path, max_files }),
    }),
  requestDatasetDownload: (datasetId: string) =>
    req<{ dataset_id: string; download_status: string; approval_required: boolean; message: string; licence_name: string }>(
      `/api/datasets/${encodeURIComponent(datasetId)}/request-download`,
      { method: "POST" }
    ),

  runBenchmark: () => req<BenchmarkRunRecord>("/api/benchmarks/run", { method: "POST" }),
  listBenchmarks: () => req<BenchmarkRunRecord[]>("/api/benchmarks"),
  seedBenchmarkCase: () => req<CaseRecord>("/api/benchmarks/seed-synthetic", { method: "POST" }),
  seedAdvancedSynthetic: () => req<AdvancedSynthSeedResult>("/api/datasets/seed-advanced-synthetic", { method: "POST" }),
  compareGroundTruth: (caseId: string) => req<GroundTruthCompareResult>(`/api/cases/${encodeURIComponent(caseId)}/ground-truth-compare`),
  prepareTrainingPreview: (payload: { dataset_ids: string[]; include_synthetic_benchmark_cases: boolean; max_examples_per_category?: number }) =>
    req<TrainingPrepResponse>("/api/training/prepare-preview", { method: "POST", body: JSON.stringify(payload) }),

  // Phase 2B: Unified Innovation & Crash Test Workspaces (/api/v1 compatibility layer)
  getV1Overview: (caseId: string) =>
    req<V1CaseOverview>(`/api/v1/cases/${encodeURIComponent(caseId)}/overview`),
  getV1HypothesisArena: (caseId: string) =>
    req<V1HypothesisArenaResponse>(`/api/v1/cases/${encodeURIComponent(caseId)}/hypotheses`),
  reviewV1Hypothesis: (
    caseId: string,
    hypothesisId: string,
    payload: { action: "RETAIN" | "REJECT" | "REQUEST_EVIDENCE" | "COMMENT"; comment?: string; reason?: string; requestedEvidence?: string; reviewer?: string }
  ) =>
    req<{ hypothesis: V1HypothesisItem; review: V1ReviewRecord }>(
      `/api/v1/cases/${encodeURIComponent(caseId)}/hypotheses/${encodeURIComponent(hypothesisId)}/review`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  getV1DevilsAdvocate: (caseId: string) =>
    req<V1DevilsAdvocateResponse>(`/api/v1/cases/${encodeURIComponent(caseId)}/challenges`),
  reviewV1Challenge: (
    caseId: string,
    challengeId: string,
    payload: { status: "OPEN" | "ACCEPTED" | "REJECTED" | "REQUIRES_VERIFICATION"; comment?: string; reason?: string; reviewer?: string }
  ) =>
    req<{ challenge: V1ChallengeItem; review: V1ReviewRecord }>(
      `/api/v1/cases/${encodeURIComponent(caseId)}/challenges/${encodeURIComponent(challengeId)}/review`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  getV1Contradictions: (caseId: string, includeFormattingOnly = false) =>
    req<V1ContradictionExplorerResponse>(
      `/api/v1/cases/${encodeURIComponent(caseId)}/contradictions?includeFormattingOnly=${includeFormattingOnly ? "true" : "false"}`
    ),
  reviewV1Contradiction: (
    caseId: string,
    contradictionId: string,
    payload: { status: "UNRESOLVED" | "UNDER_REVIEW" | "RESOLVED" | "DISMISSED"; comment?: string; reason?: string; reviewer?: string }
  ) =>
    req<{ contradiction: V1ContradictionItem; review: V1ReviewRecord }>(
      `/api/v1/cases/${encodeURIComponent(caseId)}/contradictions/${encodeURIComponent(contradictionId)}/review`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  getV1EvidenceShadow: (caseId: string) =>
    req<V1EvidenceShadowResponse>(`/api/v1/cases/${encodeURIComponent(caseId)}/evidence-shadow`),
  getV1SimulationScenarios: (caseId: string) =>
    req<V1SimulationScenario[]>(`/api/v1/cases/${encodeURIComponent(caseId)}/simulations/scenarios`),
  runV1Simulation: (
    caseId: string,
    payload: { simulationType: string; config: Record<string, unknown>; actor?: string }
  ) =>
    req<V1SimulationRun>(`/api/v1/cases/${encodeURIComponent(caseId)}/simulations/run`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getV1Simulations: (caseId: string) =>
    req<V1SimulationRun[]>(`/api/v1/cases/${encodeURIComponent(caseId)}/simulations`),
  getV1RobustnessReport: (caseId: string) =>
    req<V1RobustnessReport>(`/api/v1/cases/${encodeURIComponent(caseId)}/robustness-report`),
  getV1RobustnessReportMarkdown: (caseId: string) =>
    reqText(`/api/v1/cases/${encodeURIComponent(caseId)}/robustness-report?format=markdown`),
  getV1Audit: (caseId: string) =>
    req<V1AuditResponse>(`/api/v1/cases/${encodeURIComponent(caseId)}/audit`),
  recomputeIntelligence: (caseId: string) =>
    req<Record<string, unknown>>(`/api/cases/${encodeURIComponent(caseId)}/intelligence/recompute`, { method: "POST" }),
  createHypothesis: (
    caseId: string,
    payload: {
      title: string;
      description: string;
      supporting_evidence: Array<{ evidence_id: string; source_location: string; excerpt?: string }>;
      contradicting_evidence: Array<{ evidence_id: string; source_location: string; excerpt?: string }>;
      assumptions: string[];
      missing_evidence: string[];
      unresolved_questions: string[];
    }
  ) =>
    req<Record<string, unknown>>(`/api/cases/${encodeURIComponent(caseId)}/hypotheses`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  reviewEvidenceGap: (
    caseId: string,
    gapId: string,
    payload: { status: "open" | "acquired_or_resolved" | "accepted_limitation"; notes: string }
  ) =>
    req<Record<string, unknown>>(
      `/api/cases/${encodeURIComponent(caseId)}/evidence-gaps/${encodeURIComponent(gapId)}/review`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  // Approach 3: Justification, Disambiguation, Feedback Gateway, Self-Correction & Learning
  selectJustifiedEvidence: (
    caseId: string,
    payload: { query_or_task: string; task_type?: "evidence_selection" | "report_generation"; top_k?: number; run_adaptive_correction?: boolean }
  ) =>
    req<{
      decision: EvidenceSelectionDecision;
      adaptive_budget: { depth_profile: string; max_correction_loops: number; complexity_reasons: string[] };
      iterations: CorrectionIterationRecord[];
      escalated_human_review: boolean;
      stopped_reason: string;
    }>(`/api/cases/${encodeURIComponent(caseId)}/justification/select`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listJustificationDecisions: (caseId: string) =>
    req<EvidenceSelectionDecision[]>(`/api/cases/${encodeURIComponent(caseId)}/justification/decisions`),

  getJustificationDecision: (decisionId: string) =>
    req<{ decision: EvidenceSelectionDecision; iterations: CorrectionIterationRecord[] }>(
      `/api/justification/decisions/${encodeURIComponent(decisionId)}`
    ),

  triggerSelfCorrection: (decisionId: string, payload: { feedback_id?: string; force_max_loops?: number }) =>
    req<{
      decision: EvidenceSelectionDecision;
      correction_loops_executed_now: number;
      escalated_human_review: boolean;
      stopped_reason: string;
      learning_record_id: string | null;
      iterations: CorrectionIterationRecord[];
    }>(`/api/justification/decisions/${encodeURIComponent(decisionId)}/self-correct`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  submitFeedback: (payload: {
    feedback_text: string;
    proposed_correction_text?: string;
    feedback_category?: string;
    context_id?: string | null;
    decision_id?: string | null;
    ui_case_id?: string | null;
    explicit_case_id?: string | null;
    referenced_evidence?: Array<{ evidence_id: string; source_location?: string; note?: string }>;
    expected_selected_evidence_ids?: string[];
    start_new_context?: boolean;
  }) =>
    req<{ feedback: FeedbackEntryRecord; context_session: FeedbackContextSession }>("/api/learning/feedback", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listFeedbackEntries: (params: { case_id?: string; outcome?: string; status?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.case_id) qs.set("case_id", params.case_id);
    if (params.outcome && params.outcome !== "all") qs.set("outcome", params.outcome);
    if (params.status && params.status !== "all") qs.set("status", params.status);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return req<FeedbackEntryRecord[]>(`/api/learning/feedback${suffix}`);
  },

  listFeedbackContexts: (caseId?: string) =>
    req<FeedbackContextSession[]>(caseId ? `/api/learning/contexts?case_id=${encodeURIComponent(caseId)}` : "/api/learning/contexts"),
  getFeedbackContext: (contextId: string) =>
    req<FeedbackContextSession>(`/api/learning/contexts/${encodeURIComponent(contextId)}`),

  clarifyFeedback: (
    feedbackId: string,
    payload: {
      action: "confirm_case" | "switch_case" | "confirm_multi_case" | "quarantine" | "clarify_text";
      intended_case_id?: string;
      multi_case_ids?: string[];
      clarification_note?: string;
    }
  ) =>
    req<{ feedback: FeedbackEntryRecord; context_session: FeedbackContextSession; previous_context_preserved?: string }>(
      `/api/learning/feedback/${encodeURIComponent(feedbackId)}/clarify`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  switchFeedbackContext: (newCaseId: string, reason = "") =>
    req<FeedbackContextSession>("/api/learning/contexts/switch", {
      method: "POST",
      body: JSON.stringify({ new_case_id: newCaseId, reason }),
    }),

  reviewFeedback: (
    feedbackId: string,
    payload: {
      decision: "accept" | "reject" | "quarantine" | "incorporate";
      notes?: string;
      override_reason?: string;
      associated_case_id?: string;
    }
  ) =>
    req<{ feedback: FeedbackEntryRecord; learning_record_id: string | null }>(
      `/api/learning/feedback/${encodeURIComponent(feedbackId)}/review`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  getFeedbackHistory: (feedbackId: string) =>
    req<FeedbackStatusEventItem[]>(`/api/learning/feedback/${encodeURIComponent(feedbackId)}/history`),

  getLearningMetrics: (caseId?: string) =>
    req<LearningDashboardMetrics>(caseId ? `/api/learning/metrics?case_id=${encodeURIComponent(caseId)}` : "/api/learning/metrics"),

  listLearningMemory: (params: { case_id?: string; split?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.case_id) qs.set("case_id", params.case_id);
    if (params.split && params.split !== "all") qs.set("split", params.split);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return req<ValidatedLearningMemoryItem[]>(`/api/learning/memory${suffix}`);
  },

  listLearningPolicies: () =>
    req<{
      active_policy_version: string;
      policies: LearningPolicyVersionItem[];
      comparisons: PolicyBenchmarkComparisonItem[];
    }>("/api/learning/policies"),

  trainLearningPolicy: (autoPromoteIfBetter = false, notes = "") =>
    req<Record<string, unknown>>("/api/learning/policies/train", {
      method: "POST",
      body: JSON.stringify({ auto_promote_if_better: autoPromoteIfBetter, notes }),
    }),

  benchmarkLearningPolicies: (baselinePolicyVersion: string, candidatePolicyVersion: string, heldoutCaseIds: string[] = []) =>
    req<PolicyBenchmarkComparisonItem>("/api/learning/policies/benchmark", {
      method: "POST",
      body: JSON.stringify({
        baseline_policy_version: baselinePolicyVersion,
        candidate_policy_version: candidatePolicyVersion,
        heldout_case_ids: heldoutCaseIds,
      }),
    }),

  promoteLearningPolicy: (candidatePolicyVersion: string, reason = "") =>
    req<LearningPolicyVersionItem>("/api/learning/policies/promote", {
      method: "POST",
      body: JSON.stringify({ candidate_policy_version: candidatePolicyVersion, reason }),
    }),

  rollbackLearningPolicy: (targetPolicyVersion: string, reason = "") =>
    req<LearningPolicyVersionItem>("/api/learning/policies/rollback", {
      method: "POST",
      body: JSON.stringify({ target_policy_version: targetPolicyVersion, reason }),
    }),
};
