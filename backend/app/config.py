"""Isolated runtime configuration for CASEWEAVE v2 (port 8001 / UI port 3001)."""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


V2_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("CASEWEAVE_V2_DATA_DIR", str(V2_ROOT / "data")))
LOGS_DIR = DATA_DIR / "logs"
STORAGE_DIR = DATA_DIR / "storage"
VAULT_DIR = STORAGE_DIR / "vault"
WORKING_DIR = STORAGE_DIR / "working"
REPORTS_DIR = STORAGE_DIR / "reports"
TEMP_DIR = STORAGE_DIR / "tmp"
MODELS_DIR = DATA_DIR / "models"
DATASETS_DIR = DATA_DIR / "datasets"
TRAINING_DIR = DATA_DIR / "training_prepared"
DEFAULT_DB_PATH = DATA_DIR / "caseweave_v2.db"
DB_PATH = Path(os.environ.get("CASEWEAVE_V2_DB_PATH", str(DEFAULT_DB_PATH)))
IS_STAGING_DB = bool(
    os.environ.get("CASEWEAVE_V2_DB_PATH")
    and DB_PATH.resolve() != DEFAULT_DB_PATH.resolve()
)
SETTINGS_FILE = DATA_DIR / "settings.json"
FRONTEND_DIST_DIR = V2_ROOT / "frontend" / "dist"


def ensure_directories() -> None:
    """Create all isolated CASEWEAVE v2 local storage and log directories without mutating model junctions."""
    for directory in (DATA_DIR, LOGS_DIR, STORAGE_DIR, VAULT_DIR, WORKING_DIR, REPORTS_DIR, TEMP_DIR, MODELS_DIR, DATASETS_DIR, TRAINING_DIR):
        if directory == MODELS_DIR:
            try:
                is_junc = bool(hasattr(directory, "is_junction") and directory.is_junction())
                if is_junc or directory.is_symlink() or directory.exists():
                    continue
            except OSError:
                # Never attempt to create or modify through a protected/external junction.
                continue
        directory.mkdir(parents=True, exist_ok=True)


def get_approved_dataset_import_roots() -> list[Path]:
    """Return resolved allowlisted root directories for local dataset imports.

    Always includes the active isolated DATASETS_DIR. Additional directories may only be
    granted explicitly via CASEWEAVE_V2_APPROVED_DATASET_DIRS (os.pathsep-delimited);
    filesystem roots (e.g. C:\\ or /) are rejected to preserve local-first isolation.
    """
    roots: list[Path] = []
    seen: set[str] = set()
    candidates: list[str] = [str(DATASETS_DIR)]
    extra = os.environ.get("CASEWEAVE_V2_APPROVED_DATASET_DIRS", "")
    if extra.strip():
        candidates.extend(part.strip() for part in extra.split(os.pathsep) if part.strip())
    for raw in candidates:
        try:
            resolved = Path(raw).expanduser().resolve()
        except OSError:
            continue
        # Never allow a bare filesystem root to bypass isolation.
        if resolved.parent == resolved:
            continue
        key = str(resolved).lower() if os.name == "nt" else str(resolved)
        if key not in seen:
            seen.add(key)
            roots.append(resolved)
    return roots


def is_localhost_url(url: str) -> bool:
    """Strictly allow loopback addresses only for optional local AI services."""
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"}


def resolve_tool_binary(name: str) -> str | None:
    """Locate an optional local binary on PATH, configured tools dir, bundled .tools, or local Ollama install."""
    on_path = shutil.which(name)
    if on_path:
        return on_path
    exe_name = f"{name}.exe" if os.name == "nt" and not name.lower().endswith(".exe") else name
    candidate_roots: list[Path] = []
    seen_roots: set[str] = set()

    def _add_root(candidate: Path) -> None:
        key = str(candidate).lower() if os.name == "nt" else str(candidate)
        if key not in seen_roots:
            seen_roots.add(key)
            candidate_roots.append(candidate)

    for env_key in ("CASEWEAVE_V2_TOOLS_DIR", "CASEWEAVE_TOOLS_DIR"):
        raw_dir = os.environ.get(env_key, "").strip()
        if raw_dir:
            _add_root(Path(raw_dir).expanduser())

    # Include up to two parent levels so both root checkouts and nested staging workspaces locate SBH\.tools.
    for ancestor in (V2_ROOT, V2_ROOT.parent, V2_ROOT.parent.parent):
        if ancestor == ancestor.parent:
            continue
        _add_root(ancestor / ".tools")

    sub_dirs = {
        "ollama": ["ollama"],
        "tesseract": ["tesseract"],
        "ffmpeg": ["ffmpeg/bin", "ffmpeg"],
        "ffprobe": ["ffmpeg/bin", "ffmpeg"],
        "whisper": ["whisper"],
        "llama-server": ["llamacpp", "llama.cpp"],
        "bsdtar": ["bsdtar"],
        "unrar": ["unrar"],
    }.get(name.lower(), [name.lower()])
    if name.lower() == "bsdtar" and os.name == "nt":
        win_tar = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe"
        try:
            if win_tar.exists():
                return str(win_tar)
        except OSError:
            pass
    for root in candidate_roots:
        for sub in sub_dirs:
            cand = root / sub / exe_name
            try:
                if cand.exists() and cand.is_file():
                    return str(cand)
            except OSError:
                continue
    if name.lower() == "ollama" and os.name == "nt":
        ollama_candidates: list[Path] = []
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files").strip()
        if local_app_data:
            ollama_candidates.append(Path(local_app_data) / "Programs" / "Ollama" / "ollama.exe")
        if program_files:
            ollama_candidates.append(Path(program_files) / "Ollama" / "ollama.exe")
        for cand in ollama_candidates:
            try:
                if cand.exists() and cand.is_file():
                    return str(cand)
            except OSError:
                continue
    return None


def _python_module_available(module_name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(module_name) is not None


def detect_optional_system_tools() -> dict[str, Any]:
    """Detect optional external local forensic binaries and Python modules without requiring internet."""
    tesseract = resolve_tool_binary("tesseract")
    rapidocr = _python_module_available("rapidocr_onnxruntime")
    ffprobe = resolve_tool_binary("ffprobe")
    ffmpeg = resolve_tool_binary("ffmpeg")
    whisper_cli = resolve_tool_binary("whisper")
    faster_whisper = _python_module_available("faster_whisper")
    whisper_models_dir = MODELS_DIR / "whisper"
    try:
        whisper_model_ready = whisper_models_dir.exists() and any(whisper_models_dir.iterdir())
    except OSError:
        whisper_model_ready = False
    return {
        "tesseract_ocr": {
            "available": bool(tesseract),
            "path": tesseract,
            "purpose": "Tesseract OCR binary for photos and scanned PDFs",
        },
        "local_ocr_fallback": {
            "available": bool(tesseract or rapidocr),
            "engine": "tesseract" if tesseract else ("rapidocr_onnxruntime" if rapidocr else None),
            "path": tesseract or ("venv:rapidocr_onnxruntime" if rapidocr else None),
            "purpose": "Offline local OCR (Tesseract or user-space RapidOCR ONNX)",
        },
        "ffprobe": {"available": bool(ffprobe), "path": ffprobe, "purpose": "Deep codec/stream probing for video and audio"},
        "ffmpeg": {"available": bool(ffmpeg), "path": ffmpeg, "purpose": "Media frame sampling and audio transcoding"},
        "whisper_cli": {
            "available": bool(whisper_cli or (faster_whisper and whisper_model_ready)),
            "library_installed": faster_whisper,
            "model_weights_ready": whisper_model_ready,
            "path": whisper_cli or ("venv:faster_whisper" if faster_whisper else None),
            "purpose": "Offline speech-to-text audio transcription (requires local Whisper model weights)",
        },
    }


@dataclass
class RuntimeSettings:
    """Mutable local-only runtime preferences for CASEWEAVE v2."""

    bind_host: str = "127.0.0.1"
    bind_port: int = 8001
    max_upload_mb: int = 500
    extraction_timeout_seconds: int = 60
    retention_days: int = 90
    auth_mode: str = "demo"
    archive_max_files: int = 800
    archive_max_uncompressed_mb: int = 300
    archive_max_compression_ratio: int = 50
    archive_max_depth: int = 3
    sqlite_max_rows_per_table: int = 3000
    video_max_frames_sample: int = 4
    video_audio_extract_max_seconds: int = 600
    whisper_timeout_seconds: int = 120
    ai_provider: str = "deterministic"
    ollama_enabled: bool = False
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:1.5b"
    llamacpp_base_url: str = "http://127.0.0.1:8080"
    llamacpp_model: str = "qwen2.5-3b-instruct-q4_k_m.gguf"
    active_investigator: str = "Lead Investigator (Local)"
    privacy_lock_offline: bool = True
    cross_case_learning_enabled: bool = True
    allowed_localhost_origins: list[str] = field(
        default_factory=lambda: [
            "http://127.0.0.1:3001",
            "http://localhost:3001",
            "http://127.0.0.1:8001",
            "http://localhost:8001",
        ]
    )

    @property
    def max_upload_bytes(self) -> int:
        return max(1, int(self.max_upload_mb)) * 1024 * 1024

    @property
    def archive_max_uncompressed_bytes(self) -> int:
        return max(1, int(self.archive_max_uncompressed_mb)) * 1024 * 1024


def load_settings() -> RuntimeSettings:
    ensure_directories()
    defaults = RuntimeSettings()
    if not SETTINGS_FILE.exists():
        save_settings(defaults)
        return defaults
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        data = asdict(defaults)
        for key, value in raw.items():
            if key in data:
                data[key] = value
        if not is_localhost_url(str(data.get("ollama_base_url", ""))):
            data["ollama_base_url"] = defaults.ollama_base_url
            data["ollama_enabled"] = False
        if not is_localhost_url(str(data.get("llamacpp_base_url", ""))):
            data["llamacpp_base_url"] = defaults.llamacpp_base_url
        if data.get("ai_provider") not in {"deterministic", "ollama", "llamacpp"}:
            data["ai_provider"] = "deterministic"
        if data.get("bind_host") not in {"127.0.0.1", "localhost"}:
            data["bind_host"] = "127.0.0.1"
        return RuntimeSettings(**data)
    except Exception:
        return defaults


def save_settings(settings: RuntimeSettings) -> RuntimeSettings:
    ensure_directories()
    if not is_localhost_url(settings.ollama_base_url):
        raise ValueError("Only localhost URLs are permitted for optional local AI services.")
    if not is_localhost_url(settings.llamacpp_base_url):
        raise ValueError("Only localhost URLs are permitted for local llama.cpp endpoints.")
    if settings.ai_provider not in {"deterministic", "ollama", "llamacpp"}:
        settings.ai_provider = "deterministic"
    if settings.bind_host not in {"127.0.0.1", "localhost"}:
        settings.bind_host = "127.0.0.1"
    if settings.auth_mode not in {"demo", "local_login"}:
        settings.auth_mode = "demo"
    SETTINGS_FILE.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
    return settings


def update_settings(patch: dict[str, Any]) -> RuntimeSettings:
    current = load_settings()
    data = asdict(current)
    allowed = {
        "max_upload_mb",
        "extraction_timeout_seconds",
        "retention_days",
        "auth_mode",
        "archive_max_files",
        "archive_max_uncompressed_mb",
        "archive_max_compression_ratio",
        "archive_max_depth",
        "sqlite_max_rows_per_table",
        "video_max_frames_sample",
        "video_audio_extract_max_seconds",
        "whisper_timeout_seconds",
        "ai_provider",
        "ollama_enabled",
        "ollama_base_url",
        "ollama_model",
        "llamacpp_base_url",
        "llamacpp_model",
        "active_investigator",
        "privacy_lock_offline",
        "cross_case_learning_enabled",
    }
    for key, value in patch.items():
        if key in allowed and value is not None:
            data[key] = value
    return save_settings(RuntimeSettings(**data))
