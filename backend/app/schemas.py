"""Pydantic request schemas for CASEWEAVE v2 API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class CaseCreateRequest(BaseModel):
    case_id: str | None = Field(default=None, max_length=32)
    title: str = Field(..., min_length=2, max_length=200)
    case_reference: str = Field(default="", max_length=64)
    description: str = Field(default="", max_length=4000)
    lead_investigator: str | None = Field(default=None, max_length=128)


class CaseUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    case_reference: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=4000)
    lead_investigator: str | None = Field(default=None, max_length=128)
    status: str | None = Field(default=None, pattern="^(active|archived)$")


class AnomalyReviewRequest(BaseModel):
    verification_status: str = Field(..., pattern="^(Confirmed|Rejected|Requires further examination|Requires verification)$")
    investigator_notes: str = Field(default="", max_length=4000)
    case_id: str | None = Field(default=None, max_length=32)
    expected_status: str | None = Field(
        default=None,
        pattern="^(Confirmed|Rejected|Requires further examination|Requires verification)$",
    )
    expected_reviewed_at: str | None = Field(default=None, max_length=64)


class InvestigatorReviewCreateRequest(BaseModel):
    target_type: str = Field(
        ...,
        pattern="^(ai_interpretation|finding|hypothesis|challenge|contradiction|evidence_gap|entity_proposal|timeline_event)$",
    )
    target_id: str = Field(..., min_length=2, max_length=64)
    decision: str = Field(
        ...,
        pattern="^(approved|rejected|requires_verification|comment)$",
    )
    notes: str = Field(default="", max_length=4000)
    reviewer: str | None = Field(default=None, max_length=128)


class EntityProposalReviewRequest(BaseModel):
    status: str = Field(..., pattern="^(confirmed_same|rejected_distinct|pending)$")
    notes: str = Field(default="", max_length=1000)


class AssistantQueryRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    persist_justification: bool = False


class WorkspaceAIInterpretRequest(BaseModel):
    simulation_id: str | None = Field(default=None, max_length=64)
    focus_question: str | None = Field(default=None, max_length=1000)


class SettingsUpdateRequest(BaseModel):
    max_upload_mb: int | None = Field(default=None, ge=1, le=2048)
    extraction_timeout_seconds: int | None = Field(default=None, ge=5, le=600)
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    auth_mode: str | None = Field(default=None, pattern="^(demo|local_login)$")
    archive_max_files: int | None = Field(default=None, ge=10, le=5000)
    archive_max_uncompressed_mb: int | None = Field(default=None, ge=10, le=2048)
    archive_max_compression_ratio: int | None = Field(default=None, ge=5, le=500)
    archive_max_depth: int | None = Field(default=None, ge=1, le=5)
    sqlite_max_rows_per_table: int | None = Field(default=None, ge=50, le=20000)
    video_max_frames_sample: int | None = Field(default=None, ge=1, le=12)
    video_audio_extract_max_seconds: int | None = Field(default=None, ge=30, le=3600)
    whisper_timeout_seconds: int | None = Field(default=None, ge=15, le=600)
    ai_provider: str | None = Field(default=None, pattern="^(deterministic|ollama|llamacpp)$")
    ollama_enabled: bool | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    llamacpp_base_url: str | None = None
    llamacpp_model: str | None = None
    active_investigator: str | None = Field(default=None, min_length=2, max_length=128)
    privacy_lock_offline: bool | None = None
    cross_case_learning_enabled: bool | None = None


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=4, max_length=128)


class DatasetCreateRequest(BaseModel):
    dataset_id: str | None = Field(default=None, max_length=40)
    name: str = Field(..., min_length=2, max_length=200)
    publisher: str = Field(..., min_length=2, max_length=160)
    category: str = Field(..., min_length=2, max_length=64)
    source_url: str = Field(default="", max_length=500)
    dataset_type: str = Field(default="synthetic", pattern="^(synthetic|real|mixed)$")
    formats: list[str] = Field(default_factory=list)
    size_label: str = Field(default="Unknown", max_length=64)
    licence_name: str = Field(..., min_length=2, max_length=160)
    licence_url: str = Field(default="", max_length=500)
    attribution_required: bool = True
    commercial_permitted: str = Field(default="unknown", pattern="^(yes|no|conditional|unknown)$")
    training_permitted: str = Field(default="restricted", pattern="^(allowed|restricted|prohibited|unknown)$")
    privacy_risk: str = Field(default="low", pattern="^(low|medium|high)$")
    notes: str = Field(default="", max_length=4000)


class DatasetLocalImportRequest(BaseModel):
    local_path: str = Field(..., min_length=2, max_length=500)
    max_files: int = Field(default=200, ge=1, le=2000)


class TrainingPrepRequest(BaseModel):
    dataset_ids: list[str] = Field(default_factory=list)
    include_synthetic_benchmark_cases: bool = False
    max_examples_per_category: int = Field(default=25, ge=1, le=500)


class EvidenceReferenceSchema(BaseModel):
    evidence_id: str = Field(..., min_length=3, max_length=40)
    source_location: str = Field(default="document", min_length=1, max_length=256)
    event_id: str | None = Field(default=None, max_length=40)
    excerpt: str | None = Field(default=None, max_length=500)
    timestamp: str | None = Field(default=None, max_length=128)


class HypothesisCreateRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=240)
    description: str = Field(..., min_length=5, max_length=4000)
    supporting_evidence: list[EvidenceReferenceSchema] = Field(default_factory=list)
    contradicting_evidence: list[EvidenceReferenceSchema] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)


class HypothesisReviewRequest(BaseModel):
    status: str = Field(..., pattern="^(active|investigator_confirmed|investigator_rejected|needs_verification)$")
    review_notes: str = Field(default="", max_length=4000)
    case_id: str | None = Field(default=None, max_length=32)


class ContradictionReviewRequest(BaseModel):
    resolution_status: str = Field(
        ...,
        pattern="^(unresolved|under_review|resolved_timezone_or_format|resolved_verified|dismissed)$",
    )
    resolution_notes: str = Field(default="", max_length=4000)
    case_id: str | None = Field(default=None, max_length=32)


class ChallengeReviewRequest(BaseModel):
    status: str = Field(..., pattern="^(open|investigator_acknowledged|mitigated|dismissed|requires_verification)$")
    resolution_notes: str = Field(default="", max_length=4000)
    case_id: str | None = Field(default=None, max_length=32)


class EvidenceGapReviewRequest(BaseModel):
    status: str = Field(..., pattern="^(open|acquired_or_resolved|accepted_limitation)$")
    notes: str = Field(default="", max_length=4000)
    case_id: str | None = Field(default=None, max_length=32)


class TimestampAdjustmentSchema(BaseModel):
    event_id: str = Field(..., min_length=2, max_length=64)
    delta_minutes: int = Field(default=0, ge=-10080, le=10080)
    bound_note: str | None = Field(default=None, max_length=256)


class SimulationRunRequest(BaseModel):
    simulation_type: str = Field(
        ...,
        pattern="^(source_removal|timestamp_uncertainty|identity_uncertainty|hypothesis_comparison)$",
    )
    removed_evidence_ids: list[str] = Field(default_factory=list)
    jitter_minutes: int = Field(default=15, ge=1, le=720)
    event_adjustments: list[TimestampAdjustmentSchema] = Field(default_factory=list)
    drop_or_split_entity_ids: list[str] = Field(default_factory=list)
    hypothesis_ids: list[str] = Field(default_factory=list)


class V1HypothesisReviewRequest(BaseModel):
    action: str = Field(..., pattern="^(RETAIN|REJECT|REQUEST_EVIDENCE|COMMENT)$")
    comment: str = Field(default="", max_length=4000)
    reason: str | None = Field(default=None, max_length=4000)
    requestedEvidence: str | None = Field(default=None, max_length=2000)
    reviewer: str | None = Field(default=None, max_length=128)


class V1ChallengeReviewRequest(BaseModel):
    status: str = Field(..., pattern="^(OPEN|ACCEPTED|REJECTED|REQUIRES_VERIFICATION)$")
    comment: str = Field(default="", max_length=4000)
    reason: str | None = Field(default=None, max_length=4000)
    reviewer: str | None = Field(default=None, max_length=128)


class V1ContradictionReviewRequest(BaseModel):
    status: str = Field(..., pattern="^(UNRESOLVED|UNDER_REVIEW|RESOLVED|DISMISSED)$")
    comment: str = Field(default="", max_length=4000)
    reason: str | None = Field(default=None, max_length=4000)
    reviewer: str | None = Field(default=None, max_length=128)


class V1SimulationRunRequest(BaseModel):
    simulationType: str = Field(..., min_length=2, max_length=64)
    config: dict[str, Any] = Field(default_factory=dict)
    actor: str | None = Field(default=None, max_length=128)


class EvidenceSelectionRequest(BaseModel):
    query_or_task: str = Field(..., min_length=2, max_length=1000)
    task_type: str = Field(default="evidence_selection", pattern="^(evidence_selection|report_generation)$")
    top_k: int = Field(default=5, ge=1, le=20)
    run_adaptive_correction: bool = True


class FeedbackReferenceAttachmentSchema(BaseModel):
    evidence_id: str = Field(..., min_length=2, max_length=64)
    source_location: str = Field(default="", max_length=256)
    note: str = Field(default="", max_length=500)


class FeedbackSubmitRequest(BaseModel):
    feedback_text: str = Field(..., min_length=3, max_length=6000)
    proposed_correction_text: str = Field(default="", max_length=6000)
    feedback_category: str = Field(
        default="selection_error",
        pattern="^(selection_error|missed_evidence|overlooked_proof|reasoning_error|alternative_interpretation|missing_evidence|report_correction|general)$",
    )
    context_id: str | None = Field(default=None, max_length=48)
    decision_id: str | None = Field(default=None, max_length=48)
    ui_case_id: str | None = Field(default=None, max_length=32)
    explicit_case_id: str | None = Field(default=None, max_length=32)
    referenced_evidence: list[FeedbackReferenceAttachmentSchema] = Field(default_factory=list)
    expected_selected_evidence_ids: list[str] = Field(default_factory=list)
    start_new_context: bool = False


class FeedbackClarifyRequest(BaseModel):
    intended_case_id: str | None = Field(default=None, max_length=32)
    multi_case_ids: list[str] = Field(default_factory=list)
    action: str = Field(..., pattern="^(confirm_case|switch_case|confirm_multi_case|quarantine|clarify_text)$")
    clarification_note: str = Field(default="", max_length=2000)


class ContextSwitchRequest(BaseModel):
    new_case_id: str = Field(..., min_length=2, max_length=32)
    reason: str = Field(default="", max_length=1000)


class FeedbackReviewRequest(BaseModel):
    decision: str = Field(..., pattern="^(accept|reject|quarantine|incorporate)$")
    notes: str = Field(default="", max_length=2000)
    override_reason: str = Field(default="", max_length=2000)
    associated_case_id: str | None = Field(default=None, max_length=32)


class SelfCorrectRequest(BaseModel):
    feedback_id: str | None = Field(default=None, max_length=48)
    force_max_loops: int | None = Field(default=None, ge=1, le=5)


class PolicyTrainRequest(BaseModel):
    auto_promote_if_better: bool = False
    notes: str = Field(default="", max_length=1000)


class PolicyBenchmarkRequest(BaseModel):
    baseline_policy_version: str = Field(default="pol-v1.0-baseline", max_length=48)
    candidate_policy_version: str = Field(..., min_length=3, max_length=48)
    heldout_case_ids: list[str] = Field(default_factory=list)


class PolicyRollbackRequest(BaseModel):
    target_policy_version: str = Field(..., min_length=3, max_length=48)
    reason: str = Field(default="", max_length=1000)


class PolicyPromoteRequest(BaseModel):
    candidate_policy_version: str = Field(..., min_length=3, max_length=48)
    reason: str = Field(default="", max_length=1000)
