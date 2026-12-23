"""Standardized forensic extraction contracts for CASEWEAVE v2."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import RuntimeSettings
from ..core.file_identifier import FileIdentificationResult
from ..intelligence.entity_extractor import ExtractedEntityRef


@dataclass
class DirectLinkRecord:
    source_type: str
    source_value: str
    relationship_type: str
    target_type: str
    target_value: str
    description: str = ""


@dataclass
class ExtractedEventRecord:
    timestamp_original: str | None
    timestamp_normalized: str | None
    timezone_info: str
    timestamp_precision: str
    event_type: str
    description: str
    source_location: str
    extraction_method: str
    entities: list[ExtractedEntityRef] = field(default_factory=list)
    location: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    confidence: float | None = None
    warnings: list[str] = field(default_factory=list)
    is_missing_timestamp: bool = False
    sort_key: str = "9999-99-99T99:99:99"
    direct_links: list[DirectLinkRecord] = field(default_factory=list)


@dataclass
class ExtractionResult:
    file_identification: FileIdentificationResult
    status: str
    extraction_method: str
    extracted_text: str = ""
    events: list[ExtractedEventRecord] = field(default_factory=list)
    entities: list[ExtractedEntityRef] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    confidence: float | None = None
    summary: str = ""
    plain_summary: str = ""


class BaseExtractor(ABC):
    name: str = "BaseExtractor"
    supported_formats: set[str] = set()

    def can_handle(self, ident: FileIdentificationResult) -> bool:
        return ident.detected_format in self.supported_formats

    @abstractmethod
    def extract(
        self,
        working_path: Path,
        ident: FileIdentificationResult,
        settings: RuntimeSettings,
    ) -> ExtractionResult:
        pass
