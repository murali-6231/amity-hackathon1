"""Audio forensics & offline local Whisper transcription extractor (WAV, MP3, M4A, AAC, OGG, FLAC) for CASEWEAVE v2."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import threading
import wave
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from pathlib import Path
from typing import Any

import mutagen
import numpy as np

from ..config import MODELS_DIR, RuntimeSettings, resolve_tool_binary
from ..core.file_identifier import FileIdentificationResult
from ..intelligence.entity_extractor import extract_transcript_entities
from ..intelligence.timestamp_normalizer import apply_media_offset
from .base import BaseExtractor, ExtractedEventRecord, ExtractionResult
from .text_structured import _make_event, _merge_entities

_MODEL_CACHE_LOCK = threading.Lock()
_MODEL_CACHE: dict[tuple[str, float, int], Any] = {}


def _get_whisper_model(model_dir: Path) -> Any:
    """Load local offline faster-whisper model (CPU int8), caching only real faster_whisper instances."""
    from faster_whisper import WhisperModel  # type: ignore

    is_real_fw = getattr(WhisperModel, "__module__", "").startswith("faster_whisper")
    if not is_real_fw:
        return WhisperModel(str(model_dir), device="cpu", compute_type="int8", local_files_only=True)

    mb = (model_dir / "model.bin").stat()
    cache_key = (str(model_dir.resolve()), mb.st_mtime, mb.st_size)
    with _MODEL_CACHE_LOCK:
        cached = _MODEL_CACHE.get(cache_key)
        if cached is not None:
            return cached
        wm = WhisperModel(str(model_dir), device="cpu", compute_type="int8", local_files_only=True)
        _MODEL_CACHE.clear()
        _MODEL_CACHE[cache_key] = wm
        return wm


def _read_16k_mono_pcm_float32(wav_path: Path) -> np.ndarray | None:
    """Read a 16 kHz, mono, 16-bit PCM WAV directly into float32 numpy array (avoids PyAV 19 metadata_errors bug)."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            if wf.getnchannels() == 1 and wf.getsampwidth() == 2 and wf.getframerate() == 16000:
                raw = wf.readframes(wf.getnframes())
                if not raw:
                    return np.zeros((0,), dtype=np.float32)
                return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    except Exception:
        return None
    return None


def _prepare_whisper_audio_input(audio_path: Path) -> tuple[np.ndarray | str, str | None]:
    """Return a 16 kHz mono float32 numpy array, converting via local FFmpeg when needed."""
    arr = _read_16k_mono_pcm_float32(audio_path)
    if arr is not None:
        return arr, None

    with tempfile.TemporaryDirectory(prefix="cw_whisper_norm_") as td:
        norm_wav = Path(td) / "audio_16k_mono.wav"
        ok, err = convert_to_16k_mono_wav(audio_path, norm_wav, timeout_s=60)
        if not ok:
            return str(audio_path), err
        arr2 = _read_16k_mono_pcm_float32(norm_wav)
        if arr2 is not None:
            return arr2, None
    return str(audio_path), "Normalized WAV could not be decoded as 16 kHz mono 16-bit PCM."


def find_valid_whisper_model_dir(whisper_root: Path | None = None) -> Path | None:
    """Return a local CTranslate2 faster-whisper directory ONLY if required model.bin + config.json exist."""
    root = whisper_root or (MODELS_DIR / "whisper")
    try:
        if not root.exists():
            return None
        if (root / "model.bin").is_file() and (root / "config.json").is_file():
            return root
        for candidate in sorted(root.iterdir()):
            if candidate.is_dir() and (candidate / "model.bin").is_file() and (candidate / "config.json").is_file():
                return candidate
    except OSError:
        return None
    return None


def _is_faster_whisper_installed() -> bool:
    try:
        return ("faster_whisper" in sys.modules) or (importlib.util.find_spec("faster_whisper") is not None)
    except Exception:
        return "faster_whisper" in sys.modules


def convert_to_16k_mono_wav(source_path: Path, output_wav: Path, *, timeout_s: int = 45) -> tuple[bool, str | None]:
    """Use local FFmpeg to extract/transcode an audio stream to 16 kHz mono PCM WAV without modifying the original."""
    ffmpeg_bin = resolve_tool_binary("ffmpeg")
    if not ffmpeg_bin:
        return False, "FFmpeg binary not found locally; audio track conversion unavailable."
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-y", "-i", str(source_path), "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", str(output_wav)],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        if proc.returncode != 0:
            err_tail = (proc.stderr or proc.stdout or "Unknown FFmpeg error").strip()[-320:]
            return False, f"FFmpeg audio extraction failed (exit {proc.returncode}): {err_tail}"
        if not output_wav.exists() or output_wav.stat().st_size <= 44:
            return False, "FFmpeg returned 0 but produced an empty WAV file (no readable audio stream)."
        return True, None
    except subprocess.TimeoutExpired:
        return False, f"FFmpeg audio extraction timed out after {timeout_s}s."
    except Exception as exc:
        return False, f"FFmpeg audio extraction error: {type(exc).__name__}: {str(exc)[:220]}"


def transcribe_audio_locally(
    audio_path: Path,
    *,
    ts_raw: str | int | float | None,
    source_label_prefix: str = "Audio Transcript",
    event_type: str = "audio_transcript_segment",
    extraction_method: str = "faster_whisper_local",
    whisper_root: Path | None = None,
    timeout_seconds: int | None = None,
) -> dict[str, Any]:
    """
    Attempt strictly offline local Whisper transcription via faster-whisper.
    Returns explicit status taxonomy instead of silently returning an empty transcript.
    """
    fw_installed = _is_faster_whisper_installed()
    model_dir = find_valid_whisper_model_dir(whisper_root)
    result: dict[str, Any] = {
        "whisper_library_installed": fw_installed,
        "whisper_local_model_ready": bool(model_dir),
        "whisper_model_name": model_dir.name if model_dir else None,
        "transcription_engine": "faster-whisper (local offline)" if (fw_installed and model_dir) else None,
        "transcription_status": "missing_model_weights",
        "transcription_error": None,
        "transcription_failure_stage": None,
        "transcript_text": "",
        "transcript_language": None,
        "transcript_language_probability": None,
        "transcript_segments": 0,
        "transcript_segments_detail": [],
        "segment_events": [],
    }

    if not fw_installed:
        result["transcription_status"] = "runtime_missing"
        result["transcription_failure_stage"] = "whisper_runtime"
        result["transcription_error"] = (
            "faster-whisper runtime is not installed in the backend Python environment; audio was not transcribed."
        )
        return result

    if not model_dir:
        wdir = whisper_root or (MODELS_DIR / "whisper")
        result["transcription_status"] = "missing_model_weights"
        result["transcription_failure_stage"] = "whisper_model_weights"
        result["transcription_error"] = (
            f"Local Whisper CTranslate2 model weights are missing in '{wdir}' "
            "(requires model.bin + config.json). Silent download is disabled."
        )
        return result

    prep_note: str | None = None
    stage = {"value": "whisper_audio_prep"}

    def _run_whisper_worker() -> tuple[list[Any] | None, Any, str | None, str | None]:
        audio_input, local_prep_note = _prepare_whisper_audio_input(audio_path)
        if isinstance(audio_input, np.ndarray) and audio_input.size == 0:
            return None, None, local_prep_note, "empty_pcm"
        stage["value"] = "whisper_model_load"
        wm = _get_whisper_model(model_dir)
        stage["value"] = "whisper_transcription"
        transcribe_kwargs: dict[str, Any] = {"beam_size": 5}
        if isinstance(audio_input, np.ndarray):
            transcribe_kwargs["vad_filter"] = True
        try:
            segments_iter, info = wm.transcribe(audio_input, **transcribe_kwargs)
        except TypeError:
            segments_iter, info = wm.transcribe(audio_input, beam_size=5)
        return list(segments_iter), info, local_prep_note, None

    try:
        if timeout_seconds is not None and int(timeout_seconds) > 0:
            bound_s = int(timeout_seconds)
            pool = ThreadPoolExecutor(max_workers=1)
            future = pool.submit(_run_whisper_worker)
            try:
                segments, info, prep_note, worker_flag = future.result(timeout=float(bound_s))
                pool.shutdown(wait=False)
            except FuturesTimeoutError:
                future.cancel()
                pool.shutdown(wait=False, cancel_futures=True)
                result["transcription_status"] = "transcription_failed"
                result["transcription_failure_stage"] = stage["value"]
                result["transcription_error"] = (
                    f"Local Whisper transcription timed out after {bound_s}s "
                    f"(audio stream preserved; stage: {stage['value']})."
                )
                return result
        else:
            segments, info, prep_note, worker_flag = _run_whisper_worker()

        if worker_flag == "empty_pcm" or segments is None:
            result["transcription_status"] = "no_speech_detected"
            result["transcription_error"] = "Audio stream contained zero readable PCM frames."
            return result

        seg_details: list[dict[str, Any]] = []
        seg_lines: list[str] = []
        seg_events: list[ExtractedEventRecord] = []
        for s in segments:
            stxt = (getattr(s, "text", "") or "").strip()
            if not stxt:
                continue
            s_start = round(float(getattr(s, "start", 0.0) or 0.0), 2)
            s_end = round(float(getattr(s, "end", s_start) or s_start), 2)
            avg_lp = getattr(s, "avg_logprob", None)
            no_sp = getattr(s, "no_speech_prob", None)
            seg_loc = f"{source_label_prefix} {s_start:.1f}s-{s_end:.1f}s"
            seg_lines.append(f"[{s_start:.1f}s -> {s_end:.1f}s] {stxt}")
            seg_entry: dict[str, Any] = {"start_seconds": s_start, "end_seconds": s_end, "text": stxt}
            if avg_lp is not None:
                seg_entry["avg_logprob"] = round(float(avg_lp), 3)
            if no_sp is not None:
                seg_entry["no_speech_prob"] = round(float(no_sp), 3)
            seg_details.append(seg_entry)
            seg_ts = apply_media_offset(ts_raw, s_start)
            seg_ev = ExtractedEventRecord(
                timestamp_original=seg_ts.original,
                timestamp_normalized=seg_ts.normalized_iso,
                timezone_info=seg_ts.timezone_info,
                timestamp_precision=seg_ts.precision,
                event_type=event_type,
                description=f"Spoken [{s_start:.1f}s -> {s_end:.1f}s]: {stxt[:320]}",
                source_location=seg_loc,
                extraction_method=extraction_method,
                entities=extract_transcript_entities(
                    stxt,
                    source_location=seg_loc,
                    extraction_method=extraction_method,
                ),
                confidence=None,
                warnings=list(seg_ts.warnings),
                is_missing_timestamp=seg_ts.is_missing,
                sort_key=seg_ts.sort_key,
            )
            seg_events.append(seg_ev)
        result["transcript_language"] = getattr(info, "language", None)
        lang_prob = getattr(info, "language_probability", None)
        if lang_prob is not None:
            result["transcript_language_probability"] = round(float(lang_prob), 3)
        result["transcript_segments"] = len(seg_details)
        result["transcript_segments_detail"] = seg_details[:200]
        result["segment_events"] = seg_events[:100]
        if seg_lines:
            result["transcription_status"] = "completed"
            result["transcript_text"] = "\n".join(seg_lines)
        else:
            result["transcription_status"] = "no_speech_detected"
            result["transcription_error"] = "Local Whisper ran successfully, but no recognizable speech segments were detected."
    except Exception as exc:
        result["transcription_status"] = "transcription_failed"
        result["transcription_failure_stage"] = stage["value"]
        note_suffix = f" [audio prep note: {prep_note}]" if prep_note else ""
        result["transcription_error"] = f"Local Whisper transcription failed at {stage['value']} ({type(exc).__name__}): {str(exc)[:260]}{note_suffix}"
    return result


class AudioExtractor(BaseExtractor):
    name = "AudioExtractor"
    supported_formats = {"wav", "mp3", "m4a", "aac", "ogg", "flac"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        meta: dict[str, Any] = {}
        warnings: list[str] = []
        limitations: list[str] = []
        errors: list[str] = []

        try:
            mf = mutagen.File(str(working_path), easy=True)
            if mf is not None:
                if getattr(mf, "info", None):
                    meta["duration_seconds"] = round(float(getattr(mf.info, "length", 0.0) or 0.0), 2)
                    meta["sample_rate"] = getattr(mf.info, "sample_rate", None)
                    meta["channels"] = getattr(mf.info, "channels", None)
                    meta["bitrate"] = getattr(mf.info, "bitrate", None)
                if mf.tags:
                    for k, v in mf.tags.items():
                        meta[f"tag_{k}"] = ", ".join(str(x) for x in v)[:240] if isinstance(v, list) else str(v)[:240]
        except Exception as exc:
            warnings.append(f"Audio tag inspection note: {exc}")

        if ident.detected_format == "wav" and "duration_seconds" not in meta:
            try:
                with wave.open(str(working_path), "rb") as wf:
                    frames, rate = wf.getnframes(), wf.getframerate()
                    meta["channels"], meta["sample_rate"] = wf.getnchannels(), rate
                    meta["duration_seconds"] = round(frames / float(rate), 2) if rate else 0.0
            except Exception as exc:
                err_detail = f"{type(exc).__name__}: {exc}" if str(exc).strip() else type(exc).__name__
                meta["transcription_status"] = "audio_extraction_failed"
                meta["transcription_error"] = f"Corrupted WAV audio stream: {err_detail}"
                return ExtractionResult(
                    file_identification=ident,
                    status="Corrupted",
                    extraction_method="wave_audio_reader",
                    metadata=meta,
                    errors=[f"Corrupted WAV audio stream: {err_detail}"],
                    summary="Corrupted WAV audio file.",
                    plain_summary="Damaged audio file could not be read.",
                )

        # Normalize non-WAV formats (or unreadable header files) to 16 kHz mono WAV inside working copy
        transcribe_target = working_path
        if ident.detected_format != "wav" or "duration_seconds" not in meta:
            norm_wav = working_path.parent / "normalized_audio_16k.wav"
            ok_conv, conv_err = convert_to_16k_mono_wav(
                working_path,
                norm_wav,
                timeout_s=min(60, max(15, int(settings.extraction_timeout_seconds))),
            )
            if ok_conv:
                transcribe_target = norm_wav
                meta["normalized_audio_bytes"] = norm_wav.stat().st_size
                if "duration_seconds" not in meta:
                    try:
                        with wave.open(str(norm_wav), "rb") as wf:
                            frames, rate = wf.getnframes(), wf.getframerate()
                            meta["channels"], meta["sample_rate"] = wf.getnchannels(), rate
                            meta["duration_seconds"] = round(frames / float(rate), 2) if rate else 0.0
                    except Exception as exc:
                        warnings.append(f"Normalized WAV header inspection note: {type(exc).__name__}: {str(exc)[:160]}")
            elif conv_err:
                warnings.append(conv_err)
                meta["audio_extraction_error"] = conv_err

        if not meta or ("duration_seconds" not in meta and not meta.get("normalized_audio_bytes")):
            meta["transcription_status"] = "audio_extraction_failed"
            err_msg = meta.get("audio_extraction_error") or "Audio container identified, but stream headers could not be decoded."
            meta["transcription_error"] = err_msg
            return ExtractionResult(
                file_identification=ident,
                status="Corrupted" if ident.detected_format in {"wav", "mp3", "m4a"} else "Partially analysed",
                extraction_method="audio_header_inspector",
                metadata=meta,
                errors=[err_msg],
                warnings=warnings,
                limitations=["Speech transcription could not run because the audio stream was unreadable."],
                summary="Audio metadata/stream unreadable.",
                plain_summary=f"Audio stream could not be decoded: {err_msg}",
            )

        ts_raw = meta.get("tag_date") or meta.get("tag_creation_time") or meta.get("tag_tdrc") or meta.get("tag_originaldate")
        if not ts_raw:
            warnings.append("No embedded recording timestamp found in audio tags.")

        tx = transcribe_audio_locally(
            transcribe_target,
            ts_raw=ts_raw,
            source_label_prefix="Audio Transcript",
            event_type="audio_transcript_segment",
            extraction_method="faster_whisper_local",
            timeout_seconds=max(5, int(getattr(settings, "whisper_timeout_seconds", 120))),
        )
        for k in (
            "whisper_library_installed",
            "whisper_local_model_ready",
            "whisper_model_name",
            "transcription_engine",
            "transcription_status",
            "transcription_error",
            "transcription_failure_stage",
            "transcript_language",
            "transcript_language_probability",
            "transcript_segments",
            "transcript_segments_detail",
        ):
            if tx.get(k) is not None or k in {"whisper_library_installed", "whisper_local_model_ready", "transcription_status"}:
                meta[k] = tx[k]

        transcript_text = str(tx["transcript_text"] or "")
        if transcript_text:
            meta["transcript_text"] = transcript_text[:30_000]

        tx_status = tx["transcription_status"]
        if tx_status == "transcription_failed":
            errors.append(str(tx["transcription_error"]))
            warnings.append(str(tx["transcription_error"]))
        elif tx_status in {"missing_model_weights", "runtime_missing"}:
            limitations.append(str(tx["transcription_error"]))
        elif tx_status == "no_speech_detected":
            warnings.append(str(tx["transcription_error"]))

        segment_events = tx["segment_events"]
        desc = f"Audio recording ({ident.detected_format.upper()}, {meta.get('duration_seconds', '?')}s, {meta.get('sample_rate', '?')}Hz)"
        events = [
            _make_event(
                ts_raw,
                event_type="audio_recording",
                description=desc,
                source_location="Audio Container Tags",
                extraction_method="mutagen_wave_extractor",
                structured_hints={"author": str(meta.get("tag_artist") or "")},
                confidence=0.84 if ts_raw else 0.72,
            )
        ] + segment_events

        # Exclude structured dict lists from plain extracted_text so entity extraction never parses Python repr syntax
        skip_keys = {"transcript_segments_detail", "transcript_text"}
        meta_text = "\n".join(f"{k}: {v}" for k, v in meta.items() if k not in skip_keys and v is not None)
        if transcript_text:
            meta_text += f"\n\n[Offline Transcript]\n{transcript_text}"

        entities = _merge_entities(events, "" if transcript_text else meta_text)
        if transcript_text:
            seen_ents = {(e.entity_type, e.normalized_value) for e in entities}
            for te in extract_transcript_entities(transcript_text, source_location="Audio Transcript", extraction_method="faster_whisper_local"):
                if (te.entity_type, te.normalized_value) not in seen_ents:
                    entities.append(te)
                    seen_ents.add((te.entity_type, te.normalized_value))

        if tx_status == "completed":
            status_out = "Successfully analysed"
            plain = f"Audio file ({meta.get('duration_seconds', '?')}s): metadata and {tx['transcript_segments']} timestamped transcript segment(s) extracted offline."
        elif tx_status == "no_speech_detected":
            status_out = "Successfully analysed"
            plain = f"Audio file ({meta.get('duration_seconds', '?')}s): metadata extracted; local Whisper ran and detected no speech."
        elif tx_status == "transcription_failed":
            status_out = "Partially analysed"
            plain = f"Audio file ({meta.get('duration_seconds', '?')}s): metadata extracted, but transcription failed ({tx['transcription_error']})."
        else:
            status_out = "Partially analysed"
            plain = f"Audio file ({meta.get('duration_seconds', '?')}s): metadata extracted; {tx['transcription_error']}"

        return ExtractionResult(
            file_identification=ident,
            status=status_out,
            extraction_method="mutagen_wave_whisper" if tx_status == "completed" else "mutagen_wave_extractor",
            extracted_text=meta_text[:60_000],
            events=events,
            entities=entities,
            metadata=meta,
            warnings=warnings,
            limitations=limitations,
            errors=errors,
            confidence=0.85 if tx_status == "completed" else 0.78,
            summary=f"Extracted audio metadata ({meta.get('duration_seconds', '?')}s) | transcription_status={tx_status}.",
            plain_summary=plain,
        )
