"""Streaming-safe video container metadata extractor (MP4, MOV, AVI, MKV, WEBM) for CASEWEAVE v2."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import struct
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..config import MODELS_DIR, RuntimeSettings, resolve_tool_binary
from ..core.file_identifier import FileIdentificationResult
from ..intelligence.entity_extractor import extract_transcript_entities
from ..intelligence.timestamp_normalizer import apply_media_offset
from .audio import convert_to_16k_mono_wav, transcribe_audio_locally
from .base import BaseExtractor, ExtractedEventRecord, ExtractionResult
from .ocr_helper import is_ocr_available, run_local_ocr
from .text_structured import _make_event, _merge_entities


MP4_EPOCH = datetime(1904, 1, 1, tzinfo=timezone.utc)


def _parse_mp4_atoms_streaming(path: Path, max_scan_bytes: int = 8 * 1024 * 1024) -> dict[str, Any]:
    info: dict[str, Any] = {}
    file_size = path.stat().st_size

    def read_mvhd(data: bytes) -> None:
        if len(data) < 20:
            return
        version = data[0]
        if version == 0 and len(data) >= 20:
            ctime, mtime, timescale, duration = struct.unpack(">IIII", data[4:20])
        elif version == 1 and len(data) >= 32:
            ctime, mtime, timescale, duration = struct.unpack(">QQIQ", data[4:32])
        else:
            return
        if timescale > 0:
            info["duration_seconds"] = round(duration / float(timescale), 2)
        if ctime > 0:
            info["creation_time"] = (MP4_EPOCH + timedelta(seconds=ctime)).isoformat()
        if mtime > 0:
            info["modification_time"] = (MP4_EPOCH + timedelta(seconds=mtime)).isoformat()

    def scan_container(handle, start: int, end: int, depth: int = 0) -> None:
        if depth > 4:
            return
        pos = start
        while pos + 8 <= end:
            handle.seek(pos)
            hdr = handle.read(8)
            if len(hdr) < 8:
                break
            size, box_type = struct.unpack(">I4s", hdr)
            hdr_len = 8
            if size == 1:
                ext = handle.read(8)
                if len(ext) < 8:
                    break
                size = struct.unpack(">Q", ext)[0]
                hdr_len = 16
            elif size == 0:
                size = end - pos
            if size < hdr_len:
                break
            name = box_type.decode("latin1", errors="replace")
            if pos + size > end:
                raise ValueError(f"Truncated MP4/MOV atom '{name}' extends past container boundary.")
            payload_start = pos + hdr_len
            box_end = pos + size
            if name in {"moov", "trak", "mdia", "udta"}:
                scan_container(handle, payload_start, box_end, depth + 1)
            elif name == "mvhd":
                to_read = min(64, box_end - payload_start)
                if to_read > 0:
                    read_mvhd(handle.read(to_read))
            elif name == "tkhd":
                data = handle.read(min(96, box_end - payload_start))
                if len(data) >= 84 and data[0] == 0:
                    width_fp, height_fp = struct.unpack(">II", data[76:84])
                    w, h = width_fp >> 16, height_fp >> 16
                    if w > 0 and h > 0:
                        info["width"], info["height"] = w, h
            elif name == "ftyp":
                data = handle.read(min(32, box_end - payload_start))
                if len(data) >= 4:
                    info["major_brand"] = data[:4].decode("ascii", errors="ignore")
            pos += size

    with path.open("rb") as fh:
        pos = 0
        scanned = 0
        while pos + 8 <= file_size and scanned < 200:
            fh.seek(pos)
            hdr = fh.read(8)
            if len(hdr) < 8:
                break
            size, box_type = struct.unpack(">I4s", hdr)
            hdr_len = 8
            if size == 1:
                ext = fh.read(8)
                if len(ext) < 8:
                    break
                size = struct.unpack(">Q", ext)[0]
                hdr_len = 16
            elif size == 0:
                size = file_size - pos
            if size < hdr_len:
                break
            name = box_type.decode("latin1", errors="replace")
            if pos + size > file_size:
                raise ValueError(f"Truncated MP4/MOV atom '{name}'.")
            if name == "ftyp":
                data = fh.read(min(32, size - hdr_len))
                if len(data) >= 4:
                    info["major_brand"] = data[:4].decode("ascii", errors="ignore")
            elif name == "moov":
                info["has_moov"] = True
                if size <= max_scan_bytes:
                    scan_container(fh, pos + hdr_len, pos + size, 1)
                break
            pos += size
            scanned += 1

    if not info.get("has_moov") and "duration_seconds" not in info:
        raise ValueError("MP4/MOV container missing required 'moov' metadata atom (truncated or corrupted).")
    if "duration_seconds" not in info and "width" not in info:
        raise ValueError("MP4/MOV 'moov' atom contained no readable media track metadata.")
    return info


def _parse_avi_header(path: Path) -> dict[str, Any]:
    info: dict[str, Any] = {}
    with path.open("rb") as fh:
        header = fh.read(4096)
    if len(header) < 64 or header[:4] != b"RIFF" or header[8:12] != b"AVI ":
        raise ValueError("Invalid RIFF/AVI header")
    idx = header.find(b"avih")
    if idx != -1 and idx + 48 <= len(header):
        chunk = header[idx + 8 : idx + 56]
        if len(chunk) >= 40:
            us_per_frame = struct.unpack("<I", chunk[0:4])[0]
            total_frames = struct.unpack("<I", chunk[16:20])[0]
            info["width"] = struct.unpack("<I", chunk[32:36])[0]
            info["height"] = struct.unpack("<I", chunk[36:40])[0]
            info["total_frames"] = total_frames
            if us_per_frame > 0 and total_frames > 0:
                info["duration_seconds"] = round((us_per_frame * total_frames) / 1_000_000.0, 2)
    return info


def _parse_fps(raw_rate: str | None) -> float | None:
    if not raw_rate:
        return None
    txt = str(raw_rate).strip()
    try:
        if "/" in txt:
            num_s, den_s = txt.split("/", 1)
            num, den = float(num_s), float(den_s)
            if den <= 0 or num <= 0:
                return None
            return round(num / den, 3)
        val = float(txt)
        return round(val, 3) if val > 0 else None
    except Exception:
        return None


def _compute_sample_timestamps(dur_s: float, max_frames: int) -> list[float]:
    """Compute strictly unique, sorted sample timestamps within [0, dur_s) without duplicates."""
    if dur_s <= 0:
        return [0.0]
    cap = max(1, min(8, int(max_frames)))
    if dur_s <= 0.25:
        return [round(max(0.0, dur_s / 2.0), 2)]
    if dur_s <= 1.0:
        target = min(cap, max(2, int(math.ceil(dur_s / 0.25))))
    else:
        target = cap
    lead = min(0.1, round(dur_s * 0.05, 2))
    tail_guard = min(0.05, round(dur_s * 0.05, 2))
    step = dur_s / float(target)
    seen: set[float] = set()
    out: list[float] = []
    for idx in range(target):
        ts = round(min(max(0.0, idx * step + lead), max(0.0, dur_s - tail_guard)), 2)
        if ts >= dur_s:
            ts = round(max(0.0, dur_s - 0.01), 2)
        if ts not in seen:
            seen.add(ts)
            out.append(ts)
    return sorted(out)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class VideoExtractor(BaseExtractor):
    name = "VideoExtractor"
    supported_formats = {"mp4", "mov", "avi", "mkv", "webm"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        meta: dict[str, Any] = {}
        warnings: list[str] = []
        limitations: list[str] = []
        fmt = ident.detected_format

        ffprobe_bin = resolve_tool_binary("ffprobe")
        ffmpeg_bin = resolve_tool_binary("ffmpeg")
        frame_errors: list[str] = []
        ffprobe_failed_msg: str | None = None
        unknown_video_streams: list[str] = []
        unknown_audio_streams: list[str] = []
        known_video_streams = 0
        known_audio_streams = 0
        try:
            meta["file_size_bytes"] = working_path.stat().st_size
        except OSError:
            pass

        if ffprobe_bin:
            try:
                proc = subprocess.run(
                    [ffprobe_bin, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(working_path)],
                    capture_output=True,
                    text=True,
                    timeout=min(15, max(5, int(settings.extraction_timeout_seconds))),
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    probe = json.loads(proc.stdout)
                    fmt_info = probe.get("format", {}) or {}
                    if fmt_info.get("format_name"):
                        meta["container_format"] = str(fmt_info["format_name"])[:120]
                    if fmt_info.get("format_long_name"):
                        meta["container_format_long"] = str(fmt_info["format_long_name"])[:160]
                    if fmt_info.get("bit_rate"):
                        try:
                            meta["bit_rate"] = int(fmt_info["bit_rate"])
                        except (TypeError, ValueError):
                            pass
                    if fmt_info.get("duration"):
                        try:
                            dur_val = float(fmt_info["duration"])
                            if dur_val > 0:
                                meta["duration_seconds"] = round(dur_val, 2)
                        except (TypeError, ValueError):
                            pass
                    for k, v in (fmt_info.get("tags", {}) or {}).items():
                        meta[f"tag_{k}"] = str(v)[:200]
                    fmt_ctime = (fmt_info.get("tags") or {}).get("creation_time")
                    if fmt_ctime:
                        meta["creation_time"] = str(fmt_ctime)[:120]
                        meta["creation_time_source"] = "container_format_tag"
                        meta["creation_time_is_metadata_only"] = True
                    streams = probe.get("streams", []) or []
                    meta["stream_count"] = len(streams)
                    for stream in streams:
                        stype = stream.get("codec_type")
                        cname = (stream.get("codec_name") or "").strip()
                        ctag = stream.get("codec_tag_string") or stream.get("codec_tag") or "unknown"
                        s_tags = stream.get("tags", {}) or {}
                        if stype == "video":
                            if cname and cname.lower() != "unknown":
                                known_video_streams += 1
                            else:
                                unknown_video_streams.append(str(ctag))
                            if "codec" not in meta:
                                meta["codec"] = cname or None
                                meta["codec_tag_string"] = stream.get("codec_tag_string")
                                meta["codec_tag"] = stream.get("codec_tag")
                                meta["width"], meta["height"] = stream.get("width"), stream.get("height")
                                raw_fps = stream.get("avg_frame_rate") or stream.get("r_frame_rate")
                                meta["frame_rate"] = stream.get("r_frame_rate") or raw_fps
                                fps_val = _parse_fps(stream.get("avg_frame_rate")) or _parse_fps(stream.get("r_frame_rate"))
                                if fps_val is not None:
                                    meta["frame_rate_fps"] = fps_val
                            if "duration_seconds" not in meta and stream.get("duration"):
                                try:
                                    sdur = float(stream["duration"])
                                    if sdur > 0:
                                        meta["duration_seconds"] = round(sdur, 2)
                                except (TypeError, ValueError):
                                    pass
                            if "creation_time" not in meta and s_tags.get("creation_time"):
                                meta["creation_time"] = str(s_tags["creation_time"])[:120]
                                meta["creation_time_source"] = "video_stream_tag"
                                meta["creation_time_is_metadata_only"] = True
                        elif stype == "audio":
                            if cname and cname.lower() != "unknown":
                                known_audio_streams += 1
                            else:
                                unknown_audio_streams.append(str(ctag))
                            if "audio_codec" not in meta:
                                meta["audio_codec"] = cname or None
                                meta["audio_codec_tag_string"] = stream.get("codec_tag_string")
                                meta["audio_codec_tag"] = stream.get("codec_tag")
                                meta["audio_sample_rate"] = stream.get("sample_rate")
                                meta["audio_channels"] = stream.get("channels")
                            if "creation_time" not in meta and s_tags.get("creation_time"):
                                meta["creation_time"] = str(s_tags["creation_time"])[:120]
                                meta["creation_time_source"] = "audio_stream_tag"
                                meta["creation_time_is_metadata_only"] = True
                    meta["video_streams_count"] = known_video_streams + len(unknown_video_streams)
                    meta["audio_streams_count"] = known_audio_streams + len(unknown_audio_streams)
                    meta["has_video_stream"] = meta["video_streams_count"] > 0
                    meta["has_audio_stream"] = meta["audio_streams_count"] > 0
                    if not streams:
                        ffprobe_failed_msg = "ffprobe found no readable video or audio streams in container."
                        meta["ffprobe_error"] = ffprobe_failed_msg
                else:
                    err_tail = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[-320:]
                    ffprobe_failed_msg = f"ffprobe failed (exit {proc.returncode}): {err_tail}"
                    meta["ffprobe_error"] = ffprobe_failed_msg
                    warnings.append(ffprobe_failed_msg)
            except Exception as exc:
                ffprobe_failed_msg = f"ffprobe error: {type(exc).__name__}: {str(exc)[:220]}"
                meta["ffprobe_error"] = ffprobe_failed_msg
                warnings.append(ffprobe_failed_msg)

        try:
            if fmt in {"mp4", "mov"} and "duration_seconds" not in meta:
                mp4_meta = _parse_mp4_atoms_streaming(working_path)
                had_ctime = "creation_time" in meta
                meta.update({k: v for k, v in mp4_meta.items() if k not in meta})
                if not had_ctime and meta.get("creation_time"):
                    meta["creation_time_source"] = "mp4_mvhd"
                    meta["creation_time_is_metadata_only"] = True
            elif fmt == "avi" and "duration_seconds" not in meta:
                meta.update(_parse_avi_header(working_path))
            elif fmt in {"mkv", "webm"} and "duration_seconds" not in meta and not meta.get("width"):
                with working_path.open("rb") as fh:
                    head = fh.read(65536)
                meta.setdefault("container", fmt.upper())
                if b"Lavf" in head:
                    meta.setdefault("muxer", "libavformat/FFmpeg")
        except Exception as exc:
            return ExtractionResult(
                file_identification=ident,
                status="Corrupted",
                extraction_method="video_header_parser",
                errors=[f"Video container appears corrupted or truncated: {exc}"],
                confidence=0.15,
                summary=f"Corrupted {fmt.upper()} video.",
                plain_summary=f"Corrupted {fmt.upper()} video: file is truncated or damaged.",
            )

        frame_ocr_snippets: list[str] = []
        transcript_text_block = ""
        sampled_frames: list[dict[str, Any]] = []
        frame_events: list[ExtractedEventRecord] = []
        errors: list[str] = []
        # Valid container parsed by ffprobe whose streams ALL use unknown/unsupported codecs -> Unsupported format
        # (Corrupted/truncated containers and empty-stream failures remain Corrupted / Processing failed.)
        if (
            ffprobe_bin
            and not ffprobe_failed_msg
            and known_video_streams == 0
            and known_audio_streams == 0
            and (unknown_video_streams or unknown_audio_streams)
        ):
            codec_parts: list[str] = []
            if unknown_video_streams:
                meta["frame_extraction_status"] = "unsupported_codec"
                codec_parts.append(f"video codec tag(s): {', '.join(unknown_video_streams)}")
            else:
                meta["frame_extraction_status"] = "skipped_no_video_stream"
            if unknown_audio_streams:
                meta["audio_extraction_status"] = "unsupported_codec"
                meta["transcription_status"] = "unsupported_codec"
                codec_parts.append(f"audio codec tag(s): {', '.join(unknown_audio_streams)}")
            else:
                meta["audio_extraction_status"] = "no_audio_track"
                meta["transcription_status"] = "no_audio_track"
            codec_detail = "; ".join(codec_parts)
            unsup_msg = f"Unsupported or unknown codec in {fmt.upper()} container ({codec_detail})."
            meta["unsupported_codec_details"] = codec_detail
            ts_raw = meta.get("creation_time") or meta.get("tag_creation_time")
            return ExtractionResult(
                file_identification=ident,
                status="Unsupported format",
                extraction_method="ffprobe_video_inspector",
                extracted_text="\n".join(f"{k}: {v}" for k, v in meta.items() if v is not None)[:20_000],
                events=[
                    _make_event(
                        ts_raw,
                        event_type="video_recording",
                        description=f"Video ({fmt.upper()}) container metadata read; {unsup_msg}",
                        source_location="Video Container Metadata",
                        extraction_method="ffprobe_video_inspector",
                        confidence=0.65,
                    )
                ],
                metadata=meta,
                warnings=[unsup_msg],
                limitations=["Original file remains safely preserved in the Evidence Vault; codec decoding is unavailable with installed FFmpeg decoders."],
                errors=[unsup_msg],
                confidence=0.35,
                summary=f"Unsupported codec in {fmt.upper()} container ({codec_detail}).",
                plain_summary=unsup_msg,
            )

        dur_s = float(meta.get("duration_seconds") or 0.0)
        has_video_stream = bool(meta.get("width") and meta.get("height"))
        meta.setdefault("has_video_stream", has_video_stream)
        if ffprobe_bin and not ffprobe_failed_msg:
            meta.setdefault("has_audio_stream", bool(meta.get("audio_codec") or unknown_audio_streams))
        ocr_text_frames = 0
        ocr_empty_frames = 0
        ocr_failed_frames = 0
        dup_frames = 0
        if ffmpeg_bin and has_video_stream:
            frames_dir = working_path.parent / "sampled_frames"
            frames_dir.mkdir(parents=True, exist_ok=True)
            for stale in frames_dir.glob("frame_*.png"):
                try:
                    stale.unlink()
                except OSError:
                    pass
            max_frames = max(1, min(8, int(getattr(settings, "video_max_frames_sample", 4))))
            sample_timestamps = _compute_sample_timestamps(dur_s, max_frames)
            if dur_s <= 0:
                warnings.append("Video duration is missing or 0s; attempting single fallback frame extraction at 0.00s.")
            frame_timeout = min(15, max(5, int(settings.extraction_timeout_seconds)))
            ocr_ready, ocr_engine_default = is_ocr_available()
            if not ocr_ready:
                limitations.append("No local OCR engine (Tesseract or RapidOCR) is available; sampled frames were not OCR-scanned.")
            seen_frame_hashes: dict[str, int] = {}
            for idx, ts_sec in enumerate(sample_timestamps, start=1):
                frame_out = frames_dir / f"frame_{idx:02d}_{ts_sec:.2f}s.png"
                try:
                    cmd = [ffmpeg_bin, "-nostdin", "-y"]
                    if ts_sec > 0:
                        cmd.extend(["-ss", f"{ts_sec:.2f}"])
                    cmd.extend(["-i", str(working_path), "-frames:v", "1", str(frame_out)])
                    fproc = subprocess.run(
                        cmd,
                        capture_output=True,
                        text=True,
                        timeout=frame_timeout,
                        check=False,
                    )
                    if fproc.returncode == 0 and frame_out.exists() and frame_out.stat().st_size > 0:
                        frame_sha = _sha256_file(frame_out)
                        dup_of = seen_frame_hashes.get(frame_sha)
                        if dup_of is None:
                            seen_frame_hashes[frame_sha] = idx
                        else:
                            dup_frames += 1
                        f_info: dict[str, Any] = {
                            "frame_index": idx,
                            "frame_file": frame_out.name,
                            "frame_path": f"sampled_frames/{frame_out.name}",
                            "offset_seconds": ts_sec,
                            "video_timestamp_seconds": ts_sec,
                            "frame_size_bytes": frame_out.stat().st_size,
                            "frame_sha256": frame_sha[:16],
                            "extraction_status": "extracted",
                        }
                        if dup_of is not None:
                            f_info["duplicate_of_frame_index"] = dup_of
                        if ocr_ready:
                            try:
                                ocr_res = run_local_ocr(frame_out, timeout_seconds=min(12, frame_timeout))
                                note_low = (ocr_res.note or "").lower()
                                ocr_has_error = bool(
                                    ocr_res.note
                                    and (
                                        not ocr_res.available
                                        or any(k in note_low for k in ("error", "failed", "timeout", "timed out", "skipped"))
                                    )
                                )
                                f_info["ocr_engine"] = ocr_res.engine or ocr_engine_default
                                if ocr_has_error:
                                    ocr_failed_frames += 1
                                    f_info["ocr_status"] = "ocr_failed"
                                    f_info["ocr_error"] = str(ocr_res.note)[:200]
                                    warnings.append(f"Frame #{idx} @{ts_sec:.2f}s OCR issue: {ocr_res.note}")
                                elif ocr_res.text.strip():
                                    ocr_text_frames += 1
                                    clean_ocr = ocr_res.text.strip()
                                    f_info["ocr_status"] = "text_extracted"
                                    f_info["ocr_text"] = clean_ocr[:300]
                                    f_info["ocr_confidence"] = ocr_res.confidence
                                    frame_ocr_snippets.append(f"[Frame #{idx} @ {ts_sec:.2f}s] {clean_ocr}")
                                    frame_ts = apply_media_offset(meta.get("creation_time") or meta.get("tag_creation_time"), ts_sec)
                                    frame_events.append(
                                        ExtractedEventRecord(
                                            timestamp_original=frame_ts.original,
                                            timestamp_normalized=frame_ts.normalized_iso,
                                            timezone_info=frame_ts.timezone_info,
                                            timestamp_precision=frame_ts.precision,
                                            event_type="video_frame_ocr",
                                            description=f"Video frame #{idx} @ {ts_sec:.2f}s OCR ({ocr_res.engine}): {clean_ocr[:220]}",
                                            source_location=f"video frame #{idx} @{ts_sec:.2f}s",
                                            extraction_method=f"ffmpeg_frame_ocr_{ocr_res.engine}",
                                            confidence=ocr_res.confidence or 0.78,
                                            warnings=list(frame_ts.warnings),
                                            is_missing_timestamp=frame_ts.is_missing,
                                            sort_key=frame_ts.sort_key,
                                        )
                                    )
                                else:
                                    ocr_empty_frames += 1
                                    f_info["ocr_status"] = "no_text_detected"
                            except Exception as ocr_exc:
                                ocr_failed_frames += 1
                                err_txt = f"{type(ocr_exc).__name__}: {str(ocr_exc)[:180]}"
                                f_info["ocr_status"] = "ocr_failed"
                                f_info["ocr_error"] = err_txt
                                warnings.append(f"Frame #{idx} @{ts_sec:.2f}s OCR exception: {err_txt}")
                        else:
                            f_info["ocr_status"] = "ocr_unavailable"
                        sampled_frames.append(f_info)
                    else:
                        err_tail = (fproc.stderr or fproc.stdout or f"exit {fproc.returncode}").strip()[-240:]
                        frame_errors.append(f"Frame #{idx} @{ts_sec:.2f}s extraction failed (exit {fproc.returncode}): {err_tail}")
                except subprocess.TimeoutExpired:
                    frame_errors.append(f"Frame #{idx} @{ts_sec:.2f}s extraction timed out after {frame_timeout}s.")
                except Exception as exc:
                    frame_errors.append(f"Frame #{idx} @{ts_sec:.2f}s extraction error: {type(exc).__name__}: {str(exc)[:200]}")

            meta["frames_attempted"] = len(sample_timestamps)
            meta["frames_extracted"] = len(sampled_frames)
            meta["frames_failed"] = len(frame_errors)
            meta["sampled_frames_count"] = len(sampled_frames)
            meta["duplicate_frames_count"] = dup_frames
            meta["ocr_frames_with_text"] = ocr_text_frames
            meta["ocr_frames_empty"] = ocr_empty_frames
            meta["ocr_frames_failed"] = ocr_failed_frames
            if not ocr_ready:
                meta["ocr_status_summary"] = "ocr_unavailable"
            elif ocr_failed_frames and (ocr_text_frames or ocr_empty_frames):
                meta["ocr_status_summary"] = "partial_ocr_failure"
            elif ocr_failed_frames:
                meta["ocr_status_summary"] = "ocr_failed"
            elif ocr_text_frames:
                meta["ocr_status_summary"] = "text_extracted"
            elif sampled_frames:
                meta["ocr_status_summary"] = "no_text_detected"
            else:
                meta["ocr_status_summary"] = "no_frames_extracted"
            if sampled_frames:
                meta["sampled_frames"] = sampled_frames
            if frame_errors:
                meta["frame_extraction_errors"] = frame_errors[:8]
                errors.extend(frame_errors[:4])
                warnings.append(f"Frame extraction encountered {len(frame_errors)} error(s) out of {len(sample_timestamps)} attempted sample(s).")
            if sampled_frames and not frame_errors:
                meta["frame_extraction_status"] = "completed" if dur_s > 0 else "partial"
            elif sampled_frames and frame_errors:
                meta["frame_extraction_status"] = "partial"
            else:
                meta["frame_extraction_status"] = "failed"
        elif not ffmpeg_bin:
            meta["frame_extraction_status"] = "ffmpeg_missing"
        else:
            meta["frame_extraction_status"] = "skipped_no_video_stream"
            warnings.append("No video stream found in container; frame extraction skipped.")

        if ffmpeg_bin and dur_s > 0:
            # Extract bounded audio track into working copy directory for offline inspection/local Whisper transcription
            max_audio_dur = int(getattr(settings, "video_audio_extract_max_seconds", 600))
            if not ffprobe_bin and not meta.get("audio_codec"):
                meta["audio_extraction_status"] = "ffprobe_missing_unknown"
                meta["transcription_status"] = "runtime_missing"
                warnings.append("ffprobe is unavailable; audio-stream presence could not be probed.")
            elif not meta.get("audio_codec"):
                meta["audio_extraction_status"] = "no_audio_track"
                meta["transcription_status"] = "no_audio_track"
            elif dur_s > max_audio_dur:
                meta["audio_extraction_status"] = "skipped_too_long"
                meta["transcription_status"] = "skipped_too_long"
                warnings.append(f"Video duration ({dur_s:.1f}s) exceeds audio extraction limit ({max_audio_dur}s).")
            else:
                wav_out = working_path.parent / "extracted_audio.wav"
                ok_wav, wav_err = convert_to_16k_mono_wav(
                    working_path,
                    wav_out,
                    timeout_s=min(60, max(20, int(settings.extraction_timeout_seconds))),
                )
                if not ok_wav:
                    meta["audio_extraction_status"] = "audio_extraction_failed"
                    meta["audio_extraction_error"] = wav_err
                    meta["audio_extraction_failure_stage"] = "ffmpeg_audio_extraction"
                    meta["transcription_status"] = "audio_extraction_failed"
                    meta["transcription_failure_stage"] = "ffmpeg_audio_extraction"
                    meta["transcription_error"] = wav_err
                    errors.append(str(wav_err))
                    warnings.append(str(wav_err))
                else:
                    meta["audio_extraction_status"] = "extracted"
                    meta["extracted_audio_path"] = str(wav_out)
                    meta["extracted_audio_bytes"] = wav_out.stat().st_size
                    ts_for_audio = meta.get("creation_time") or meta.get("tag_creation_time")
                    tx = transcribe_audio_locally(
                        wav_out,
                        ts_raw=ts_for_audio,
                        source_label_prefix="Video Audio",
                        event_type="video_audio_transcript_segment",
                        extraction_method="ffmpeg_wav_faster_whisper",
                        timeout_seconds=max(1, int(getattr(settings, "whisper_timeout_seconds", 120))),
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
                    frame_events.extend(tx["segment_events"])
                    if tx["transcript_text"]:
                        transcript_text_block = str(tx["transcript_text"])
                        meta["transcript_text"] = transcript_text_block[:30_000]
                        meta["audio_transcript_language"] = tx["transcript_language"]
                    if tx["transcription_status"] == "transcription_failed":
                        errors.append(str(tx["transcription_error"]))
                        warnings.append(str(tx["transcription_error"]))
                    elif tx["transcription_status"] in {"missing_model_weights", "runtime_missing"}:
                        limitations.append(str(tx["transcription_error"]))
                    elif tx["transcription_status"] == "no_speech_detected":
                        warnings.append(str(tx["transcription_error"]))
        elif not ffmpeg_bin:
            meta.setdefault("audio_extraction_status", "ffmpeg_missing")
            meta.setdefault("transcription_status", "runtime_missing")
        else:
            meta.setdefault("audio_extraction_status", "skipped_zero_duration")
            meta.setdefault("transcription_status", "skipped_zero_duration")

        if ffprobe_failed_msg and not has_video_stream and meta.get("audio_extraction_status") not in {"extracted"}:
            errors.append(ffprobe_failed_msg)

        if not ffprobe_bin:
            limitations.append("Optional ffprobe is not installed; deep stream/codec probing was not run.")
        if not ffmpeg_bin:
            meta.setdefault("audio_extraction_status", "ffmpeg_missing")
            meta.setdefault("transcription_status", "runtime_missing")
            limitations.append("Optional ffmpeg is not installed; frame-by-frame visual analysis and audio extraction/transcription were not run.")
        elif meta.get("transcription_status") == "completed":
            limitations.append(
                f"FFmpeg/FFprobe sampled {len(sampled_frames)} frame(s) and transcribed {meta.get('transcript_segments', 0)} audio segment(s) locally; automated object/face recognition is not enabled."
            )
        else:
            limitations.append(
                f"FFmpeg/FFprobe extracted metadata and sampled {len(sampled_frames)} frame(s); automated object/face recognition is not enabled."
            )

        ts_raw = meta.get("creation_time") or meta.get("tag_creation_time")
        rec_warnings: list[str] = []
        if not ts_raw:
            warnings.append("Video container has no embedded recording creation timestamp.")
        else:
            rec_warnings.append("Container/file creation_time is embedded file metadata and does not independently establish when an incident occurred.")

        desc = f"Video ({fmt.upper()}) {meta.get('width', '?')}x{meta.get('height', '?')} duration={meta.get('duration_seconds', '?')}s"
        events = [
            _make_event(
                ts_raw,
                event_type="video_recording",
                description=desc,
                source_location="Video Container Metadata",
                extraction_method="ffprobe_video_inspector" if ffprobe_bin else "streaming_video_header_parser",
                confidence=0.88 if ts_raw else 0.72,
                extra_warnings=rec_warnings,
            )
        ] + frame_events
        skip_meta_keys = {"sampled_frames", "transcript_segments_detail", "transcript_text", "frame_extraction_errors"}
        meta_text = "\n".join(f"{k}: {v}" for k, v in meta.items() if k not in skip_meta_keys and v is not None)
        if frame_ocr_snippets:
            meta_text += "\n\n[Sampled Frame OCR]\n" + "\n".join(frame_ocr_snippets)
        if transcript_text_block:
            meta_text += "\n\n[Offline Audio Transcript]\n" + transcript_text_block
        entities = _merge_entities(events, "" if transcript_text_block else meta_text)
        if transcript_text_block:
            seen_ents = {(e.entity_type, e.normalized_value) for e in entities}
            for te in extract_transcript_entities(transcript_text_block, source_location="Video Audio Transcript", extraction_method="ffmpeg_wav_faster_whisper"):
                if (te.entity_type, te.normalized_value) not in seen_ents:
                    entities.append(te)
                    seen_ents.add((te.entity_type, te.normalized_value))

        # Distinguish failed vs partially analysed honestly (never hide frame/audio/codec failures)
        frame_st = meta.get("frame_extraction_status")
        audio_st = meta.get("audio_extraction_status")
        tx_st = meta.get("transcription_status")
        all_media_failed = (
            (frame_st == "failed" and audio_st not in {"extracted"})
            or (bool(ffprobe_failed_msg) and not has_video_stream and audio_st not in {"extracted"})
            or (frame_st in {"skipped_no_video_stream", "skipped_zero_duration"} and audio_st == "audio_extraction_failed")
        )
        result_status = "Processing failed" if all_media_failed else "Partially analysed"

        tx_note = (
            f", {meta.get('transcript_segments', 0)} audio transcript segment(s)"
            if tx_st == "completed"
            else (
                f", audio extracted (transcription: {tx_st})"
                if audio_st == "extracted"
                else (f", audio status: {audio_st}" if audio_st in {"no_audio_track", "audio_extraction_failed", "skipped_too_long", "ffmpeg_missing"} else "")
            )
        )
        frame_note = (
            f", {len(sampled_frames)} frame(s) sampled"
            if sampled_frames
            else (f", frame extraction: {frame_st}" if frame_st in {"failed", "ffmpeg_missing", "skipped_no_video_stream"} else "")
        )
        return ExtractionResult(
            file_identification=ident,
            status=result_status,
            extraction_method="ffmpeg_ffprobe_video_extractor" if ffmpeg_bin else "streaming_video_header_parser",
            extracted_text=meta_text[:60_000],
            events=events,
            entities=entities,
            metadata=meta,
            warnings=warnings,
            limitations=limitations,
            errors=errors,
            confidence=0.25 if all_media_failed else (0.84 if sampled_frames and not frame_errors else 0.72),
            summary=f"Video ({meta.get('width', '?')}x{meta.get('height', '?')}, {meta.get('duration_seconds', '?')}s, frames={frame_st}, audio={audio_st}, tx={tx_st}).",
            plain_summary=(
                f"Video ({fmt.upper()}, {meta.get('duration_seconds', '?')}s): "
                + ("media extraction failed" if all_media_failed else "technical metadata extracted")
                + frame_note
                + tx_note
                + (f", OCR read {sum(1 for e in frame_events if e.event_type == 'video_frame_ocr')} frame(s)" if any(e.event_type == "video_frame_ocr" for e in frame_events) else "")
                + (f" ({len(errors)} error(s) recorded)" if errors else "")
                + "."
            ),
        )
