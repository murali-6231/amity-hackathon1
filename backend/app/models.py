"""SQLAlchemy ORM models for CASEWEAVE v2."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="investigator")
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    salt: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Case(Base):
    __tablename__ = "cases"

    case_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    case_reference: Mapped[str] = mapped_column(String(64), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    lead_investigator: Mapped[str] = mapped_column(String(128), default="Lead Investigator (Local)")
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    evidence_files: Mapped[list["EvidenceFile"]] = relationship(
        "EvidenceFile", back_populates="case", cascade="all, delete-orphan", passive_deletes=True
    )
    events: Mapped[list["InvestigationEvent"]] = relationship(
        "InvestigationEvent", back_populates="case", cascade="all, delete-orphan", passive_deletes=True
    )
    entities: Mapped[list["Entity"]] = relationship(
        "Entity", back_populates="case", cascade="all, delete-orphan", passive_deletes=True
    )
    anomalies: Mapped[list["AnomalyFinding"]] = relationship(
        "AnomalyFinding", back_populates="case", cascade="all, delete-orphan", passive_deletes=True
    )
    hypotheses: Mapped[list["InvestigationHypothesis"]] = relationship(
        "InvestigationHypothesis", back_populates="case", cascade="all, delete-orphan", passive_deletes=True
    )
    challenges: Mapped[list["DevilsAdvocateChallenge"]] = relationship(
        "DevilsAdvocateChallenge", back_populates="case", cascade="all, delete-orphan", passive_deletes=True
    )
    contradictions: Mapped[list["ContradictionRecord"]] = relationship(
        "ContradictionRecord", back_populates="case", cascade="all, delete-orphan", passive_deletes=True
    )
    evidence_gaps: Mapped[list["EvidenceGap"]] = relationship(
        "EvidenceGap", back_populates="case", cascade="all, delete-orphan", passive_deletes=True
    )
    simulations: Mapped[list["SimulationRun"]] = relationship(
        "SimulationRun", back_populates="case", cascade="all, delete-orphan", passive_deletes=True
    )
    reviews: Mapped[list["InvestigatorReview"]] = relationship(
        "InvestigatorReview", back_populates="case", cascade="all, delete-orphan", passive_deletes=True
    )


class EvidenceFile(Base):
    __tablename__ = "evidence_files"

    evidence_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    original_filename: Mapped[str] = mapped_column(String(260), nullable=False)
    original_relative_path: Mapped[str] = mapped_column(String(400), default="")
    safe_filename: Mapped[str] = mapped_column(String(260), nullable=False)
    stored_vault_path: Mapped[str] = mapped_column(Text, nullable=False)
    working_copy_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    declared_extension: Mapped[str] = mapped_column(String(32), default="")
    detected_mime: Mapped[str] = mapped_column(String(128), default="application/octet-stream")
    detected_format: Mapped[str] = mapped_column(String(64), default="unknown")
    magic_signature: Mapped[str] = mapped_column(String(128), default="")
    extension_mismatch: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(64), default="Uploaded", index=True)
    extraction_method: Mapped[str] = mapped_column(String(128), default="pending")
    extraction_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    extraction_summary: Mapped[str] = mapped_column(Text, default="")
    plain_summary: Mapped[str] = mapped_column(Text, default="")
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    warnings_json: Mapped[str] = mapped_column(Text, default="[]")
    limitations_json: Mapped[str] = mapped_column(Text, default="[]")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    uploaded_by: Mapped[str] = mapped_column(String(128), default="Lead Investigator (Local)")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    acquired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=True)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pre_hash_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    post_hash_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    access_count: Mapped[int] = mapped_column(Integer, default=0)
    is_duplicate_of: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    processing_progress: Mapped[int] = mapped_column(Integer, default=0)
    processing_stage: Mapped[str] = mapped_column(String(64), default="Uploaded")

    case: Mapped["Case"] = relationship("Case", back_populates="evidence_files")


class InvestigationEvent(Base):
    __tablename__ = "investigation_events"

    event_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    source_evidence_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("evidence_files.evidence_id", ondelete="CASCADE"), index=True
    )
    timestamp_original: Mapped[str | None] = mapped_column(String(128), nullable=True)
    timestamp_normalized: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    timezone_info: Mapped[str] = mapped_column(String(64), default="UNKNOWN")
    timestamp_precision: Mapped[str] = mapped_column(String(32), default="unknown")
    event_type: Mapped[str] = mapped_column(String(64), default="record", index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    entities_json: Mapped[str] = mapped_column(Text, default="[]")
    location: Mapped[str | None] = mapped_column(String(256), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_location: Mapped[str] = mapped_column(String(256), default="")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(128), default="")
    warnings_json: Mapped[str] = mapped_column(Text, default="[]")
    is_missing_timestamp: Mapped[bool] = mapped_column(Boolean, default=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_key: Mapped[str] = mapped_column(String(64), default="9999-99-99T99:99:99", index=True)

    case: Mapped["Case"] = relationship("Case", back_populates="events")


class Entity(Base):
    __tablename__ = "entities"

    entity_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    value: Mapped[str] = mapped_column(String(256), nullable=False)
    normalized_value: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    display_label: Mapped[str] = mapped_column(String(256), nullable=False)
    mention_count: Mapped[int] = mapped_column(Integer, default=1)
    first_seen: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_seen: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_evidence_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)

    case: Mapped["Case"] = relationship("Case", back_populates="entities")


class EntityResolutionProposal(Base):
    __tablename__ = "entity_resolution_proposals"

    proposal_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    entity_a_id: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_b_id: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_a_label: Mapped[str] = mapped_column(String(256), nullable=False)
    entity_b_label: Mapped[str] = mapped_column(String(256), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    similarity_score: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending")
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")


class RelationshipEdge(Base):
    __tablename__ = "relationship_edges"

    edge_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    source_node_id: Mapped[str] = mapped_column(String(64), nullable=False)
    target_node_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_node_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_node_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_label: Mapped[str] = mapped_column(String(256), nullable=False)
    target_label: Mapped[str] = mapped_column(String(256), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(64), nullable=False)
    relationship_origin: Mapped[str] = mapped_column(String(16), default="direct")
    weight: Mapped[int] = mapped_column(Integer, default=1)
    supporting_evidence_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    supporting_event_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    first_seen: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_seen: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float] = mapped_column(Float, default=0.85)
    match_reason: Mapped[str] = mapped_column(Text, default="")


class AnomalyFinding(Base):
    __tablename__ = "anomaly_findings"

    finding_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_evidence_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    relevant_timestamps_json: Mapped[str] = mapped_column(Text, default="[]")
    detection_method: Mapped[str] = mapped_column(String(128), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), default="Requires verification")
    investigator_notes: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)

    case: Mapped["Case"] = relationship("Case", back_populates="anomalies")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    log_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    evidence_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    details_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class JobStatus(Base):
    __tablename__ = "job_statuses"

    job_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    evidence_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EvidenceCustodyEvent(Base):
    __tablename__ = "evidence_custody_events"

    custody_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[str] = mapped_column(String(32), ForeignKey("evidence_files.evidence_id", ondelete="CASCADE"), index=True)
    event_action: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    sha256_observed: Mapped[str | None] = mapped_column(String(64), nullable=True)
    integrity_matched: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class DatasetRecord(Base):
    __tablename__ = "dataset_records"

    dataset_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    publisher: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_url: Mapped[str] = mapped_column(String(500), default="")
    dataset_type: Mapped[str] = mapped_column(String(32), default="synthetic")
    formats_json: Mapped[str] = mapped_column(Text, default="[]")
    size_label: Mapped[str] = mapped_column(String(64), default="Unknown")
    licence_name: Mapped[str] = mapped_column(String(160), nullable=False)
    licence_url: Mapped[str] = mapped_column(String(500), default="")
    attribution_required: Mapped[bool] = mapped_column(Boolean, default=True)
    commercial_permitted: Mapped[str] = mapped_column(String(32), default="unknown")
    training_permitted: Mapped[str] = mapped_column(String(32), default="restricted")
    privacy_risk: Mapped[str] = mapped_column(String(32), default="low")
    download_status: Mapped[str] = mapped_column(String(32), default="catalogued", index=True)
    local_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    total_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256_manifest_json: Mapped[str] = mapped_column(Text, default="{}")
    processing_status: Mapped[str] = mapped_column(String(48), default="Not imported")
    extraction_summary_json: Mapped[str] = mapped_column(Text, default="{}")
    failed_files_json: Mapped[str] = mapped_column(Text, default="[]")
    notes: Mapped[str] = mapped_column(Text, default="")
    registered_by: Mapped[str] = mapped_column(String(128), default="Lead Investigator (Local)")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class DatasetFileRecord(Base):
    __tablename__ = "dataset_files"

    file_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(String(40), ForeignKey("dataset_records.dataset_id", ondelete="CASCADE"), index=True)
    relative_path: Mapped[str] = mapped_column(String(400), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    is_duplicate_of: Mapped[str | None] = mapped_column(String(48), nullable=True)
    detected_format: Mapped[str] = mapped_column(String(64), default="unknown")
    processing_status: Mapped[str] = mapped_column(String(48), default="Registered")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    record_count: Mapped[int] = mapped_column(Integer, default=0)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class DatasetAuditLog(Base):
    __tablename__ = "dataset_audit_logs"

    log_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(96), nullable=False)
    details_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class BenchmarkRun(Base):
    __tablename__ = "benchmark_runs"

    run_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    suite_name: Mapped[str] = mapped_column(String(128), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class InvestigationHypothesis(Base):
    __tablename__ = "investigation_hypotheses"

    hypothesis_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    contradicting_evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    assumptions_json: Mapped[str] = mapped_column(Text, default="[]")
    missing_evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    unresolved_questions_json: Mapped[str] = mapped_column(Text, default="[]")
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    assessment_level: Mapped[str] = mapped_column(String(40), default="plausible_supported")
    assessment_methodology: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(40), default="active", index=True)
    is_machine_generated: Mapped[bool] = mapped_column(Boolean, default=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    case: Mapped["Case"] = relationship("Case", back_populates="hypotheses")


class DevilsAdvocateChallenge(Base):
    __tablename__ = "devils_advocate_challenges"

    challenge_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    target_type: Mapped[str] = mapped_column(String(40), nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), nullable=False)
    challenge_category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(32), default="Medium priority")
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    challenge_statement: Mapped[str] = mapped_column(Text, nullable=False)
    alternative_explanation: Mapped[str] = mapped_column(Text, default="")
    affected_evidence_references_json: Mapped[str] = mapped_column(Text, default="[]")
    affected_finding_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    verification_questions_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(40), default="open", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_notes: Mapped[str] = mapped_column(Text, default="")
    is_machine_generated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    case: Mapped["Case"] = relationship("Case", back_populates="challenges")


class ContradictionRecord(Base):
    __tablename__ = "contradiction_records"

    contradiction_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    contradiction_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(32), default="High priority")
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_formatting_or_tz_only: Mapped[bool] = mapped_column(Boolean, default=False)
    side_a_summary: Mapped[str] = mapped_column(Text, default="")
    side_b_summary: Mapped[str] = mapped_column(Text, default="")
    side_a_references_json: Mapped[str] = mapped_column(Text, default="[]")
    side_b_references_json: Mapped[str] = mapped_column(Text, default="[]")
    resolution_status: Mapped[str] = mapped_column(String(40), default="unresolved", index=True)
    resolution_notes: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_machine_generated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    case: Mapped["Case"] = relationship("Case", back_populates="contradictions")


class EvidenceGap(Base):
    __tablename__ = "evidence_gaps"

    gap_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    gap_category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    impact_level: Mapped[str] = mapped_column(String(16), default="medium", index=True)
    priority_score: Mapped[float] = mapped_column(Float, default=50.0)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    affected_references_json: Mapped[str] = mapped_column(Text, default="[]")
    recommended_records_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(40), default="open", index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_machine_generated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    case: Mapped["Case"] = relationship("Case", back_populates="evidence_gaps")


class SimulationRun(Base):
    __tablename__ = "simulation_runs"

    simulation_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    simulation_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    configuration_json: Mapped[str] = mapped_column(Text, default="{}")
    is_isolated: Mapped[bool] = mapped_column(Boolean, default=True)
    original_state_modified: Mapped[bool] = mapped_column(Boolean, default=False)
    temporary_snapshot_discarded: Mapped[bool] = mapped_column(Boolean, default=True)
    non_evidentiary_disclaimer: Mapped[str] = mapped_column(Text, default="")
    baseline_counts_json: Mapped[str] = mapped_column(Text, default="{}")
    simulated_counts_json: Mapped[str] = mapped_column(Text, default="{}")
    affected_findings_json: Mapped[str] = mapped_column(Text, default="{}")
    hypothesis_impacts_json: Mapped[str] = mapped_column(Text, default="[]")
    robustness_metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    reproducible_seed_hash: Mapped[str] = mapped_column(String(64), default="")
    created_by: Mapped[str] = mapped_column(String(128), default="Lead Investigator (Local)")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    case: Mapped["Case"] = relationship("Case", back_populates="simulations")


class InvestigatorReview(Base):
    __tablename__ = "investigator_reviews"

    review_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    target_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    target_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    decision: Mapped[str] = mapped_column(String(64), nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    reviewer: Mapped[str] = mapped_column(String(128), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    new_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_investigator_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    case: Mapped["Case"] = relationship("Case", back_populates="reviews")


class EvidenceSelectionDecision(Base):
    __tablename__ = "evidence_selection_decisions"

    decision_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    task_type: Mapped[str] = mapped_column(String(48), default="evidence_selection", index=True)
    query_or_task: Mapped[str] = mapped_column(Text, default="")
    selected_evidence_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    rejected_evidence_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    decision_details_json: Mapped[str] = mapped_column(Text, default="{}")
    initial_snapshot_json: Mapped[str] = mapped_column(Text, default="{}")
    confidence_assessment_json: Mapped[str] = mapped_column(Text, default="{}")
    policy_version: Mapped[str] = mapped_column(String(48), default="pol-v1.0-baseline", index=True)
    iteration_count: Mapped[int] = mapped_column(Integer, default=1)
    reasoning_loops: Mapped[int] = mapped_column(Integer, default=0)
    completion_status: Mapped[str] = mapped_column(String(40), default="completed", index=True)
    abstention_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_benchmark_run: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(128), default="Lead Investigator (Local)")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class FeedbackContextSession(Base):
    __tablename__ = "feedback_context_sessions"

    context_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    ui_active_case_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    confirmed_case_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    context_state: Mapped[str] = mapped_column(String(40), default="AMBIGUOUS", index=True)
    candidate_cases_json: Mapped[str] = mapped_column(Text, default="[]")
    explicit_multi_case_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    clarification_prompt: Mapped[str] = mapped_column(Text, default="")
    status_reason: Mapped[str] = mapped_column(Text, default="")
    sequence_count: Mapped[int] = mapped_column(Integer, default=0)
    case_deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    case_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_case_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    created_by: Mapped[str] = mapped_column(String(128), default="Lead Investigator (Local)")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class InvestigatorFeedbackEntry(Base):
    __tablename__ = "investigator_feedback_entries"

    feedback_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    context_id: Mapped[str] = mapped_column(
        String(48), ForeignKey("feedback_context_sessions.context_id", ondelete="CASCADE"), index=True
    )
    sequence_number: Mapped[int] = mapped_column(Integer, default=1)
    decision_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    ui_case_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    submitted_case_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    associated_case_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    multi_case_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    feedback_text: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_correction_text: Mapped[str] = mapped_column(Text, default="")
    original_conclusion_snapshot_json: Mapped[str] = mapped_column(Text, default="{}")
    feedback_category: Mapped[str] = mapped_column(String(48), default="selection_error")
    referenced_evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    expected_selected_evidence_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(48), default="submitted", index=True)
    validation_outcome: Mapped[str] = mapped_column(String(40), default="NEEDS_CLARIFICATION", index=True)
    validation_report_json: Mapped[str] = mapped_column(Text, default="{}")
    validation_override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    candidate_cases_before_json: Mapped[str] = mapped_column(Text, default="[]")
    candidate_cases_after_json: Mapped[str] = mapped_column(Text, default="[]")
    extracted_entities_json: Mapped[str] = mapped_column(Text, default="[]")
    context_decision: Mapped[str] = mapped_column(String(48), default="AMBIGUOUS")
    supporting_reasons_json: Mapped[str] = mapped_column(Text, default="[]")
    context_changes_json: Mapped[str] = mapped_column(Text, default="[]")
    investigator_clarification: Mapped[str | None] = mapped_column(Text, nullable=True)
    clarified_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    clarified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    case_deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    case_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_case_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    submitted_by: Mapped[str] = mapped_column(String(128), default="Lead Investigator (Local)")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class FeedbackStatusEvent(Base):
    """Append-only lifecycle history for investigator feedback entries."""

    __tablename__ = "feedback_status_events"

    event_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    feedback_id: Mapped[str] = mapped_column(
        String(48), ForeignKey("investigator_feedback_entries.feedback_id", ondelete="CASCADE"), index=True
    )
    from_status: Mapped[str | None] = mapped_column(String(48), nullable=True)
    to_status: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    validation_outcome: Mapped[str | None] = mapped_column(String(40), nullable=True)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="")
    details_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class ReasoningCorrectionIteration(Base):
    __tablename__ = "reasoning_correction_iterations"

    iteration_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    decision_id: Mapped[str] = mapped_column(
        String(48), ForeignKey("evidence_selection_decisions.decision_id", ondelete="CASCADE"), index=True
    )
    case_id: Mapped[str] = mapped_column(String(32), index=True)
    task_type: Mapped[str] = mapped_column(String(48), default="evidence_selection", index=True)
    feedback_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    iteration_number: Mapped[int] = mapped_column(Integer, default=0)
    workflow_stage: Mapped[str] = mapped_column(String(48), default="examine")
    is_initial_pass: Mapped[bool] = mapped_column(Boolean, default=False)
    counts_as_correction_loop: Mapped[bool] = mapped_column(Boolean, default=False)
    trigger_reason: Mapped[str] = mapped_column(Text, default="")
    identified_gap: Mapped[str] = mapped_column(Text, default="")
    reconsidered_evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    what_changed: Mapped[str] = mapped_column(Text, default="")
    why_better_supported: Mapped[str] = mapped_column(Text, default="")
    selected_evidence_after_json: Mapped[str] = mapped_column(Text, default="[]")
    previous_conclusion_json: Mapped[str] = mapped_column(Text, default="{}")
    revised_conclusion_json: Mapped[str] = mapped_column(Text, default="{}")
    validation_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    validation_checks_json: Mapped[str] = mapped_column(Text, default="{}")
    internal_reward_signal: Mapped[float] = mapped_column(Float, default=0.0)
    reward_breakdown_json: Mapped[str] = mapped_column(Text, default="{}")
    escalated_human_review: Mapped[bool] = mapped_column(Boolean, default=False)
    stopped_reason: Mapped[str] = mapped_column(String(64), default="initial_pass")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class ValidatedLearningRecord(Base):
    __tablename__ = "validated_learning_records"

    learning_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    source_case_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    feedback_id: Mapped[str | None] = mapped_column(String(48), unique=True, nullable=True)
    decision_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    task_type: Mapped[str] = mapped_column(String(48), default="evidence_selection", index=True)
    evidence_types_json: Mapped[str] = mapped_column(Text, default="[]")
    original_selection_json: Mapped[str] = mapped_column(Text, default="[]")
    original_justification: Mapped[str] = mapped_column(Text, default="")
    investigator_feedback_summary: Mapped[str] = mapped_column(Text, default="")
    feedback_validation_result: Mapped[str] = mapped_column(String(40), default="ACCEPTED")
    corrected_selection_json: Mapped[str] = mapped_column(Text, default="[]")
    supporting_evidence_refs_json: Mapped[str] = mapped_column(Text, default="[]")
    feature_vector_json: Mapped[str] = mapped_column(Text, default="{}")
    abstracted_pattern_json: Mapped[str] = mapped_column(Text, default="{}")
    cross_case_transferable: Mapped[bool] = mapped_column(Boolean, default=False)
    validation_result: Mapped[str] = mapped_column(String(40), default="verified")
    dataset_split: Mapped[str] = mapped_column(String(24), default="train", index=True)
    policy_version: Mapped[str] = mapped_column(String(48), default="pol-v1.0-baseline", index=True)
    provenance_hash: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class LearningPolicyVersion(Base):
    __tablename__ = "learning_policy_versions"

    policy_version: Mapped[str] = mapped_column(String(48), primary_key=True)
    algorithm_name: Mapped[str] = mapped_column(String(96), nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(48), default="ds-v0")
    train_record_count: Mapped[int] = mapped_column(Integer, default=0)
    validation_record_count: Mapped[int] = mapped_column(Integer, default=0)
    heldout_test_record_count: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    feature_weights_json: Mapped[str] = mapped_column(Text, default="{}")
    training_metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    eval_metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(128), default="Lead Investigator (Local)")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PolicyBenchmarkComparison(Base):
    __tablename__ = "policy_benchmark_comparisons"

    comparison_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    baseline_policy_version: Mapped[str] = mapped_column(String(48), nullable=False)
    candidate_policy_version: Mapped[str] = mapped_column(String(48), nullable=False)
    heldout_case_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    baseline_metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    candidate_metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    deltas_json: Mapped[str] = mapped_column(Text, default="{}")
    regression_detected: Mapped[bool] = mapped_column(Boolean, default=False)
    promotion_decision: Mapped[str] = mapped_column(String(40), default="evaluation_only")
    summary: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(128), default="Lead Investigator (Local)")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
