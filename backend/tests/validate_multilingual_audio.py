"""Offline multilingual validation harness for Hindi, Nepali, and code-switched audio.

Usage (staging only, strictly offline):
    python validate_multilingual_audio.py --audio <path_to_real_recording> ^
        [--reference <utf8_human_transcript.txt>] [--expected-lang hi|ne|hi-en|ne-en]

Guarantees:
- Sets HF_HUB_OFFLINE=1 and local_files_only=True (zero network calls).
- Uses Whisper Small multilingual via faster-whisper on CPU (int8).
- Keeps automatic language detection enabled (language=None) and task='transcribe'
  so original spoken language / Devanagari text is preserved without translation.
- Never modifies the main CASEWEAVE database or evidence vault.
- Never fabricates results: if no recording is supplied, prints 'Not verified'.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

STAGING_BACKEND = Path(__file__).resolve().parents[1]
if str(STAGING_BACKEND) not in sys.path:
    sys.path.insert(0, str(STAGING_BACKEND))

from app.extractors.audio import (  # noqa: E402
    _get_whisper_model,
    _prepare_whisper_audio_input,
    find_valid_whisper_model_dir,
)


def _word_error_rate(reference: str, hypothesis: str) -> float:
    ref = reference.strip().split()
    hyp = hypothesis.strip().split()
    if not ref:
        return 0.0 if not hyp else 1.0
    dp = list(range(len(hyp) + 1))
    for i, rw in enumerate(ref, start=1):
        prev, dp[0] = dp[0], i
        for j, hw in enumerate(hyp, start=1):
            cur = dp[j]
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + (0 if rw == hw else 1))
            prev = cur
    return round(dp[len(hyp)] / float(len(ref)), 3)


def _char_error_rate(reference: str, hypothesis: str) -> float:
    ref = "".join(reference.strip().split())
    hyp = "".join(hypothesis.strip().split())
    if not ref:
        return 0.0 if not hyp else 1.0
    dp = list(range(len(hyp) + 1))
    for i, rc in enumerate(ref, start=1):
        prev, dp[0] = dp[0], i
        for j, hc in enumerate(hyp, start=1):
            cur = dp[j]
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + (0 if rc == hc else 1))
            prev = cur
    return round(dp[len(hyp)] / float(len(ref)), 3)


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline Whisper Small Hindi/Nepali validator")
    parser.add_argument("--audio", type=Path, default=None, help="Path to real audio/video recording")
    parser.add_argument("--reference", type=Path, default=None, help="Optional UTF-8 human-verified reference transcript")
    parser.add_argument("--expected-lang", default=None, help="Expected tag: hi, ne, hi-en, ne-en, or en")
    parser.add_argument("--output-json", type=Path, default=None, help="Optional path to save JSON report")
    args = parser.parse_args()

    model_dir = find_valid_whisper_model_dir()
    if args.audio is None:
        status = {
            "mode": "offline_readiness_check",
            "whisper_model_dir": str(model_dir) if model_dir else None,
            "whisper_model_ready": bool(model_dir),
            "language_detection": "automatic (language=None)",
            "task": "transcribe (original language preserved; no auto-translation)",
            "validation_status": {
                "hi": "Hindi: Not verified (no real Hindi recording supplied yet).",
                "ne": "Nepali: Not verified (no real Nepali recording supplied yet).",
            },
        }
        print(json.dumps(status, indent=2, ensure_ascii=False))
        return 0

    if not args.audio.is_file():
        raise SystemExit(f"Audio file not found: {args.audio}")
    if not model_dir:
        raise SystemExit("Local Whisper Small model weights missing in models/whisper/.")

    import psutil
    proc = psutil.Process(os.getpid())
    rss_before = round(proc.memory_info().rss / (1024 * 1024), 1)
    t_load0 = time.perf_counter()
    wm = _get_whisper_model(model_dir)
    load_s = round(time.perf_counter() - t_load0, 2)

    with tempfile.TemporaryDirectory(prefix="cw_multi_val_"):
        audio_input, prep_err = _prepare_whisper_audio_input(args.audio)
        if prep_err and isinstance(audio_input, str):
            raise SystemExit(f"Audio preparation failed: {prep_err}")

        t0 = time.perf_counter()
        segments, info = wm.transcribe(
            audio_input,
            beam_size=1,
            language=None,  # Keep automatic language detection enabled
            task="transcribe",  # Preserve original spoken language (no translation)
            vad_filter=True,
        )
        seg_out = []
        raw_texts = []
        for s in segments:
            txt = (getattr(s, "text", "") or "").strip()
            if not txt:
                continue
            row = {
                "start_seconds": round(float(getattr(s, "start", 0.0) or 0.0), 2),
                "end_seconds": round(float(getattr(s, "end", 0.0) or 0.0), 2),
                "text": txt,
            }
            if getattr(s, "avg_logprob", None) is not None:
                row["avg_logprob"] = round(float(s.avg_logprob), 3)
            if getattr(s, "no_speech_prob", None) is not None:
                row["no_speech_prob"] = round(float(s.no_speech_prob), 3)
            seg_out.append(row)
            raw_texts.append(txt)
        tx_s = round(time.perf_counter() - t0, 2)

    combined = " ".join(raw_texts)
    report: dict = {
        "audio_file": str(args.audio),
        "expected_language": args.expected_lang,
        "detected_language": getattr(info, "language", None),
        "detected_language_probability": round(float(getattr(info, "language_probability", 0.0) or 0.0), 3),
        "audio_duration_seconds": round(float(getattr(info, "duration", 0.0) or 0.0), 2),
        "task": "transcribe (original language preserved)",
        "model_load_seconds": load_s,
        "transcription_seconds": tx_s,
        "rss_before_mb": rss_before,
        "rss_after_mb": round(proc.memory_info().rss / (1024 * 1024), 1),
        "segments_count": len(seg_out),
        "segments": seg_out,
        "transcript_original_language": combined,
        "contradiction_engine_note": "Automated lexical contradiction detection is English-only; preserve original transcript for investigator review/structured annotation.",
    }
    if args.reference and args.reference.is_file():
        ref_txt = args.reference.read_text(encoding="utf-8").strip()
        report["reference_transcript"] = ref_txt
        report["wer"] = _word_error_rate(ref_txt, combined)
        report["cer"] = _char_error_rate(ref_txt, combined)

    text_out = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output_json:
        args.output_json.write_text(text_out, encoding="utf-8")
    print(text_out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
