"""Modular, replaceable Sovereign Local AI Provider architecture for CASEWEAVE v2."""

from __future__ import annotations

import hashlib
import shutil
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx

from ..config import MODELS_DIR, RuntimeSettings, is_localhost_url, resolve_tool_binary
from ..core.errors import CaseweaveError


class ModelUnavailableError(CaseweaveError):
    status_code = 503
    error_code = "LOCAL_MODEL_UNAVAILABLE"


LOCAL_MODEL_CATALOG: list[dict[str, Any]] = [
    {
        "id": "qwen2.5:1.5b",
        "family": "Qwen2.5-1.5B-Instruct",
        "quantization": "Q4_K_M (4-bit GGUF)",
        "parameters": "1.5B",
        "licence": "Apache-2.0",
        "commercial_use": True,
        "disk_size_gb": 1.0,
        "min_ram_gb": 6.0,
        "ideal_vram_gb": 2.0,
        "runtime_support": ["ollama", "llamacpp"],
        "purpose": "Ultra-fast offline summarization and structured fact citation inside 2 GB VRAM / 16 GB RAM.",
    },
    {
        "id": "qwen2.5:3b-instruct-q4_K_M",
        "family": "Qwen2.5-3B-Instruct",
        "quantization": "Q4_K_M (4-bit GGUF)",
        "parameters": "3.0B",
        "licence": "Qwen Research / Apache-2.0 (check specific 3B repo tag)",
        "commercial_use": False,
        "disk_size_gb": 1.9,
        "min_ram_gb": 8.0,
        "ideal_vram_gb": 2.5,
        "runtime_support": ["ollama", "llamacpp"],
        "purpose": "Recommended balance of forensic reasoning quality and latency on 16 GB RAM + 2 GB VRAM.",
    },
    {
        "id": "llama3.2:3b-instruct-q4_K_M",
        "family": "Llama-3.2-3B-Instruct",
        "quantization": "Q4_K_M (4-bit GGUF)",
        "parameters": "3.2B",
        "licence": "Llama 3.2 Community License",
        "commercial_use": True,
        "disk_size_gb": 2.0,
        "min_ram_gb": 8.0,
        "ideal_vram_gb": 2.5,
        "runtime_support": ["ollama", "llamacpp"],
        "purpose": "Permissive local summarization & Q&A fallback on hybrid CPU/2 GB GPU.",
    },
    {
        "id": "phi3.5:3.8b-mini-instruct-q4_K_M",
        "family": "Phi-3.5-mini-instruct",
        "quantization": "Q4_K_M (4-bit GGUF)",
        "parameters": "3.8B",
        "licence": "MIT",
        "commercial_use": True,
        "disk_size_gb": 2.3,
        "min_ram_gb": 10.0,
        "ideal_vram_gb": 3.0,
        "runtime_support": ["ollama", "llamacpp"],
        "purpose": "MIT-licensed compact reasoning model; runs well in 16 GB RAM with partial GPU layers.",
    },
    {
        "id": "mistral:7b-instruct-q4_K_M",
        "family": "Mistral-7B-Instruct-v0.3",
        "quantization": "Q4_K_M (4-bit GGUF)",
        "parameters": "7.2B",
        "licence": "Apache-2.0",
        "commercial_use": True,
        "disk_size_gb": 4.4,
        "min_ram_gb": 14.0,
        "ideal_vram_gb": 6.0,
        "runtime_support": ["ollama", "llamacpp"],
        "purpose": "Heavyweight CPU-bound option on 2 GB VRAM; slower response times when RAM is shared with OS.",
    },
]


def _lookup_catalog_metadata(model_name: str) -> dict[str, Any]:
    low = model_name.lower().strip()
    for item in LOCAL_MODEL_CATALOG:
        if item["id"].lower() == low or low.startswith(item["id"].split(":")[0].lower()):
            return {
                "model_family": item["family"],
                "licence": item["licence"],
                "quantization": item["quantization"],
                "parameters": item["parameters"],
            }
    return {
        "model_family": model_name or "Unknown",
        "licence": "Verify local model Modelfile / GGUF card before production use",
        "quantization": "Unknown",
        "parameters": "Unknown",
    }


def scan_local_gguf_models(models_dir: Path | None = None) -> list[dict[str, Any]]:
    """Inspect local GGUF model files placed in data/models without downloading anything."""
    target = models_dir or MODELS_DIR
    try:
        if not target.exists():
            return []
        candidates = sorted(target.glob("*.gguf"))
    except OSError:
        return []
    found: list[dict[str, Any]] = []
    for p in candidates:
        try:
            stat = p.stat()
            # Hash first 1 MB + size as fast local fingerprint, or full SHA-256 if <= 20 MB
            if stat.st_size <= 20 * 1024 * 1024:
                digest = hashlib.sha256(p.read_bytes()).hexdigest()
            else:
                digest = "large-file-unhashed-until-verified"
            found.append({
                "filename": p.name,
                "path": str(p),
                "size_mb": round(stat.st_size / (1024 * 1024), 2),
                "sha256": digest,
            })
        except OSError:
            continue
    return found


DEFAULT_FORENSIC_SYSTEM_PROMPT = (
    "You are CASEWEAVE, a strict offline digital forensics assistant.\n"
    "Rules:\n"
    "1. Rely ONLY on the supplied Directly Extracted Facts, Deterministic Findings, and Unverified Hypotheses.\n"
    "2. Copy every cited identifier verbatim in brackets (e.g., [EVD-...], [FND-...], [CTR-...], [HYP-...], [CHL-...], [GAP-...], [SIM-...]). NEVER truncate or invent an ID.\n"
    "3. Keep facts, deterministic findings, allegations/statements, and unverified hypotheses strictly distinct.\n"
    "4. Correlation, timezone/formatting differences, or missing records NEVER prove guilt, theft, or tampering.\n"
    "5. Do NOT pick a single winning hypothesis or declare anyone guilty. Note uncertainty and missing records.\n"
    "6. If the supplied records do not answer the question, state clearly that evidence is insufficient and abstain.\n"
    "7. Respond concisely in 3-5 factual bullet points or short sentences. Never fabricate names, PINs, codes, or timestamps."
)


def _pack_whole_records(items: list[str], *, max_items: int, max_chars: int) -> list[str]:
    """Pack complete records without EVER slicing mid-line or truncating an evidence identifier."""
    packed: list[str] = []
    used = 0
    for raw in items:
        if len(packed) >= max_items:
            break
        line = " ".join(str(raw).split()).strip()
        if not line:
            continue
        cost = len(line) + 1
        # Always skip a record if it would overflow budget rather than cutting an ID mid-token
        if used + cost > max_chars:
            if packed:
                break
            # Even for the very first record, only include if <= hard ceiling (never chop IDs)
            if len(line) <= max_chars + 160:
                packed.append(line)
            break
        packed.append(line)
        used += cost
    return packed


@dataclass
class AIProviderHealth:
    provider_id: str
    display_name: str
    available: bool
    enabled: bool
    sovereign_local_only: bool
    endpoint: str | None
    active_model: str | None
    model_version: str | None
    licence: str | None
    installed_models: list[str] = field(default_factory=list)
    binary_installed: bool = False
    reason: str = ""
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AIProviderResult:
    ok: bool
    provider_id: str
    model_used: str
    text: str
    error: str | None = None
    used_fallback: bool = False
    duration_ms: float | None = None
    eval_count: int | None = None
    prompt_eval_count: int | None = None


class BaseLocalAIProvider(ABC):
    provider_id: str = "base"
    display_name: str = "Base Provider"

    @abstractmethod
    def check_health(self, settings: RuntimeSettings) -> AIProviderHealth:
        pass

    @abstractmethod
    def generate_grounded_summary(
        self,
        settings: RuntimeSettings,
        *,
        question: str,
        facts: list[str],
        findings: list[str],
        hypotheses: list[str],
        system_prompt: str | None = None,
        max_tokens: int = 384,
    ) -> AIProviderResult:
        pass


class DeterministicLocalProvider(BaseLocalAIProvider):
    provider_id = "deterministic"
    display_name = "Deterministic Local Engine (No LLM)"

    def check_health(self, settings: RuntimeSettings) -> AIProviderHealth:
        return AIProviderHealth(
            provider_id=self.provider_id,
            display_name=self.display_name,
            available=True,
            enabled=True,
            sovereign_local_only=True,
            endpoint="in-process",
            active_model="CASEWEAVE-Deterministic-Forensic-Rules-v2",
            model_version="2.0.0",
            licence="Local Project Code (No external weights)",
            installed_models=["CASEWEAVE-Deterministic-Forensic-Rules-v2"],
            binary_installed=True,
            reason="100% offline deterministic forensic query & correlation engine active.",
        )

    def generate_grounded_summary(
        self,
        settings: RuntimeSettings,
        *,
        question: str,
        facts: list[str],
        findings: list[str],
        hypotheses: list[str],
        system_prompt: str | None = None,
        max_tokens: int = 384,
    ) -> AIProviderResult:
        parts = []
        if facts:
            parts.append(f"Grounded in {len(facts)} directly extracted record(s)")
        if findings:
            parts.append(f"{len(findings)} deterministic analytical finding(s)")
        if hypotheses:
            parts.append(f"{len(hypotheses)} unverified hypothesis/correlation item(s)")
        summary = "; ".join(parts) + "." if parts else "No matching records found in current case evidence."
        return AIProviderResult(
            ok=True,
            provider_id=self.provider_id,
            model_used="CASEWEAVE-Deterministic-Forensic-Rules-v2",
            text=summary,
        )


class OllamaLocalProvider(BaseLocalAIProvider):
    provider_id = "ollama"
    display_name = "Local Ollama Runtime"

    def check_health(self, settings: RuntimeSettings) -> AIProviderHealth:
        binary_path = resolve_tool_binary("ollama")
        if not is_localhost_url(settings.ollama_base_url):
            return AIProviderHealth(
                provider_id=self.provider_id,
                display_name=self.display_name,
                available=False,
                enabled=False,
                sovereign_local_only=True,
                endpoint=None,
                active_model=settings.ollama_model,
                model_version=None,
                licence=None,
                binary_installed=bool(binary_path),
                reason="Blocked non-localhost URL by strict sovereign offline policy.",
                errors=["Only loopback addresses (127.0.0.1 / localhost / ::1) are allowed."],
            )
        if not settings.ollama_enabled and settings.ai_provider != "ollama":
            cat = _lookup_catalog_metadata(settings.ollama_model)
            return AIProviderHealth(
                provider_id=self.provider_id,
                display_name=self.display_name,
                available=False,
                enabled=False,
                sovereign_local_only=True,
                endpoint=settings.ollama_base_url,
                active_model=settings.ollama_model,
                model_version=cat["parameters"],
                licence=cat["licence"],
                binary_installed=bool(binary_path),
                reason="Local Ollama integration disabled in settings; deterministic fallback active.",
            )

        base = settings.ollama_base_url.rstrip("/")
        try:
            with httpx.Client(timeout=1.5) as client:
                resp = client.get(f"{base}/api/tags")
                if resp.status_code != 200:
                    return AIProviderHealth(
                        provider_id=self.provider_id,
                        display_name=self.display_name,
                        available=False,
                        enabled=True,
                        sovereign_local_only=True,
                        endpoint=base,
                        active_model=settings.ollama_model,
                        model_version=None,
                        licence=None,
                        binary_installed=bool(binary_path),
                        reason=f"Ollama daemon returned HTTP {resp.status_code}.",
                        errors=[f"Unexpected HTTP {resp.status_code} from {base}/api/tags"],
                    )
                models_raw = resp.json().get("models", [])
                names = [str(m.get("name")) for m in models_raw if m.get("name")]
                model_selected = settings.ollama_model
                match_obj = next((m for m in models_raw if m.get("name") == model_selected), None)
                details = (match_obj or {}).get("details", {}) if isinstance(match_obj, dict) else {}
                cat = _lookup_catalog_metadata(model_selected)
                model_ready = model_selected in names or any(n.split(":")[0] == model_selected.split(":")[0] for n in names)
                err_list = [] if model_ready else [f"Configured model '{model_selected}' is not installed locally. Silent download is disabled."]
                return AIProviderHealth(
                    provider_id=self.provider_id,
                    display_name=self.display_name,
                    available=model_ready,
                    enabled=True,
                    sovereign_local_only=True,
                    endpoint=base,
                    active_model=model_selected,
                    model_version=str(details.get("parameter_size") or cat["parameters"]),
                    licence=cat["licence"],
                    installed_models=names,
                    binary_installed=bool(binary_path),
                    reason="Local Ollama connected and configured model ready." if model_ready else err_list[0],
                    errors=err_list,
                )
        except Exception as exc:
            cat = _lookup_catalog_metadata(settings.ollama_model)
            return AIProviderHealth(
                provider_id=self.provider_id,
                display_name=self.display_name,
                available=False,
                enabled=True,
                sovereign_local_only=True,
                endpoint=base,
                active_model=settings.ollama_model,
                model_version=cat["parameters"],
                licence=cat["licence"],
                binary_installed=bool(binary_path),
                reason="Local Ollama daemon unreachable; deterministic fallback active.",
                errors=[f"Connection failed to {base}: {type(exc).__name__}"],
            )

    def generate_grounded_summary(
        self,
        settings: RuntimeSettings,
        *,
        question: str,
        facts: list[str],
        findings: list[str],
        hypotheses: list[str],
        system_prompt: str | None = None,
        max_tokens: int = 384,
    ) -> AIProviderResult:
        health = self.check_health(settings)
        if not health.available:
            return AIProviderResult(
                ok=False,
                provider_id=self.provider_id,
                model_used=settings.ollama_model,
                text="",
                error=health.reason or "Local Ollama model unavailable.",
                used_fallback=True,
            )

        packed_facts = _pack_whole_records(facts, max_items=10, max_chars=2200)
        packed_findings = _pack_whole_records(findings, max_items=8, max_chars=1800)
        packed_hyps = _pack_whole_records(hypotheses, max_items=5, max_chars=1200)

        sys_text = (system_prompt or DEFAULT_FORENSIC_SYSTEM_PROMPT).strip()
        user_sections = [f"Question: {question}"]
        if packed_facts:
            user_sections.append("Directly Extracted Facts:\n" + "\n".join(f"- {x}" for x in packed_facts))
        if packed_findings:
            user_sections.append("Deterministic Analytical Findings:\n" + "\n".join(f"- {x}" for x in packed_findings))
        if packed_hyps:
            user_sections.append("Unverified Hypotheses / Challenges / Gaps:\n" + "\n".join(f"- {x}" for x in packed_hyps))
        user_sections.append("Answer concisely using ONLY the records above. Copy bracketed IDs verbatim.")
        user_text = "\n\n".join(user_sections)

        base = settings.ollama_base_url.rstrip("/")
        num_predict = max(128, min(768, int(max_tokens)))
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=90.0) as client:
                resp = client.post(
                    f"{base}/api/chat",
                    json={
                        "model": settings.ollama_model,
                        "messages": [
                            {"role": "system", "content": sys_text},
                            {"role": "user", "content": user_text},
                        ],
                        "stream": False,
                        "keep_alive": "10m",
                        "options": {
                            "temperature": 0.05,
                            "top_p": 0.9,
                            "repeat_penalty": 1.05,
                            "num_ctx": 2048,
                            "num_predict": num_predict,
                        },
                    },
                )
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
                if resp.status_code == 200:
                    payload = resp.json()
                    msg = ((payload.get("message") or {}).get("content") or payload.get("response") or "").strip()
                    if msg:
                        return AIProviderResult(
                            ok=True,
                            provider_id=self.provider_id,
                            model_used=settings.ollama_model,
                            text=msg,
                            duration_ms=elapsed_ms,
                            eval_count=payload.get("eval_count"),
                            prompt_eval_count=payload.get("prompt_eval_count"),
                        )
                return AIProviderResult(
                    ok=False,
                    provider_id=self.provider_id,
                    model_used=settings.ollama_model,
                    text="",
                    error=f"Ollama returned HTTP {resp.status_code}; deterministic fallback active.",
                    used_fallback=True,
                    duration_ms=elapsed_ms,
                )
        except Exception as exc:
            return AIProviderResult(
                ok=False,
                provider_id=self.provider_id,
                model_used=settings.ollama_model,
                text="",
                error=f"Local Ollama inference failed ({type(exc).__name__}); deterministic fallback active.",
                used_fallback=True,
                duration_ms=round((time.perf_counter() - t0) * 1000, 1),
            )


class LlamaCppLocalProvider(BaseLocalAIProvider):
    provider_id = "llamacpp"
    display_name = "Local llama.cpp Server (OpenAI-Compatible Localhost)"

    def check_health(self, settings: RuntimeSettings) -> AIProviderHealth:
        binary_path = resolve_tool_binary("llama-server") or shutil.which("llama-cli")
        ggufs = scan_local_gguf_models()
        if not is_localhost_url(settings.llamacpp_base_url):
            return AIProviderHealth(
                provider_id=self.provider_id,
                display_name=self.display_name,
                available=False,
                enabled=False,
                sovereign_local_only=True,
                endpoint=None,
                active_model=settings.llamacpp_model,
                model_version=None,
                licence=None,
                binary_installed=bool(binary_path),
                reason="Blocked non-localhost llama.cpp URL by strict sovereign policy.",
                errors=["Only loopback URLs are allowed."],
            )
        base = settings.llamacpp_base_url.rstrip("/")
        if settings.ai_provider != "llamacpp":
            return AIProviderHealth(
                provider_id=self.provider_id,
                display_name=self.display_name,
                available=False,
                enabled=False,
                sovereign_local_only=True,
                endpoint=base,
                active_model=settings.llamacpp_model,
                model_version=None,
                licence="Verify local GGUF model licence",
                installed_models=[g["filename"] for g in ggufs],
                binary_installed=bool(binary_path),
                reason="llama.cpp provider inactive in settings.",
            )
        try:
            with httpx.Client(timeout=1.5) as client:
                resp = client.get(f"{base}/v1/models")
                if resp.status_code == 200:
                    data = resp.json().get("data", [])
                    ids = [str(m.get("id")) for m in data if m.get("id")]
                    return AIProviderHealth(
                        provider_id=self.provider_id,
                        display_name=self.display_name,
                        available=bool(ids),
                        enabled=True,
                        sovereign_local_only=True,
                        endpoint=base,
                        active_model=ids[0] if ids else settings.llamacpp_model,
                        model_version="GGUF Local",
                        licence=_lookup_catalog_metadata(ids[0] if ids else settings.llamacpp_model)["licence"],
                        installed_models=ids or [g["filename"] for g in ggufs],
                        binary_installed=bool(binary_path),
                        reason="Local llama.cpp server connected." if ids else "llama.cpp server running with no loaded GGUF model.",
                    )
        except Exception as exc:
            return AIProviderHealth(
                provider_id=self.provider_id,
                display_name=self.display_name,
                available=False,
                enabled=True,
                sovereign_local_only=True,
                endpoint=base,
                active_model=settings.llamacpp_model,
                model_version=None,
                licence=None,
                installed_models=[g["filename"] for g in ggufs],
                binary_installed=bool(binary_path),
                reason="Local llama.cpp server offline; deterministic fallback active.",
                errors=[f"Connection failed to {base}: {type(exc).__name__}"],
            )
        return AIProviderHealth(
            provider_id=self.provider_id,
            display_name=self.display_name,
            available=False,
            enabled=True,
            sovereign_local_only=True,
            endpoint=base,
            active_model=settings.llamacpp_model,
            model_version=None,
            licence=None,
            installed_models=[g["filename"] for g in ggufs],
            binary_installed=bool(binary_path),
            reason="Local llama.cpp server did not return valid model metadata.",
        )

    def generate_grounded_summary(
        self,
        settings: RuntimeSettings,
        *,
        question: str,
        facts: list[str],
        findings: list[str],
        hypotheses: list[str],
        system_prompt: str | None = None,
        max_tokens: int = 384,
    ) -> AIProviderResult:
        health = self.check_health(settings)
        if not health.available:
            return AIProviderResult(
                ok=False,
                provider_id=self.provider_id,
                model_used=settings.llamacpp_model,
                text="",
                error=health.reason or "Local llama.cpp server unavailable.",
                used_fallback=True,
            )
        base = settings.llamacpp_base_url.rstrip("/")
        packed_facts = _pack_whole_records(facts, max_items=10, max_chars=2200)
        packed_findings = _pack_whole_records(findings, max_items=8, max_chars=1800)
        packed_hyps = _pack_whole_records(hypotheses, max_items=5, max_chars=1200)
        sys_text = (system_prompt or DEFAULT_FORENSIC_SYSTEM_PROMPT).strip()
        user_text = (
            f"Question: {question}\n\n"
            "Directly Extracted Facts:\n" + ("\n".join(f"- {x}" for x in packed_facts) or "- None") + "\n\n"
            "Deterministic Analytical Findings:\n" + ("\n".join(f"- {x}" for x in packed_findings) or "- None") + "\n\n"
            "Unverified Hypotheses:\n" + ("\n".join(f"- {x}" for x in packed_hyps) or "- None")
        )
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=45.0) as client:
                resp = client.post(
                    f"{base}/v1/chat/completions",
                    json={
                        "model": health.active_model or settings.llamacpp_model,
                        "messages": [
                            {"role": "system", "content": sys_text},
                            {"role": "user", "content": user_text},
                        ],
                        "temperature": 0.05,
                        "max_tokens": max(128, min(768, int(max_tokens))),
                    },
                )
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
                if resp.status_code == 200:
                    choices = resp.json().get("choices", [])
                    msg = (choices[0].get("message") or {}).get("content", "") if choices else ""
                    if msg.strip():
                        return AIProviderResult(
                            ok=True,
                            provider_id=self.provider_id,
                            model_used=health.active_model or settings.llamacpp_model,
                            text=msg.strip(),
                            duration_ms=elapsed_ms,
                        )
        except Exception as exc:
            return AIProviderResult(
                ok=False,
                provider_id=self.provider_id,
                model_used=settings.llamacpp_model,
                text="",
                error=f"Local llama.cpp inference failed ({type(exc).__name__}); deterministic fallback active.",
                used_fallback=True,
                duration_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
        return AIProviderResult(
            ok=False,
            provider_id=self.provider_id,
            model_used=settings.llamacpp_model,
            text="",
            error="Local llama.cpp returned empty output; deterministic fallback active.",
            used_fallback=True,
        )


PROVIDERS: dict[str, BaseLocalAIProvider] = {
    "deterministic": DeterministicLocalProvider(),
    "ollama": OllamaLocalProvider(),
    "llamacpp": LlamaCppLocalProvider(),
}


def get_ai_provider(settings: RuntimeSettings) -> BaseLocalAIProvider:
    return PROVIDERS.get(settings.ai_provider, PROVIDERS["deterministic"])


def inspect_all_providers(settings: RuntimeSettings) -> dict[str, Any]:
    active = get_ai_provider(settings)
    all_status = {pid: prov.check_health(settings).to_dict() for pid, prov in PROVIDERS.items()}
    return {
        "active_provider_id": active.provider_id,
        "active_health": all_status[active.provider_id],
        "providers": all_status,
        "local_gguf_files": scan_local_gguf_models(),
        "sovereignty_policy": {
            "external_apis_allowed": False,
            "silent_model_downloads": False,
            "automatic_external_fallback": False,
            "deterministic_fallback_enabled": True,
        },
    }
