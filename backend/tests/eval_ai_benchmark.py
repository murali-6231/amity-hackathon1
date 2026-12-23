"""Repeatable 20-query read-only AI evaluation benchmark for CASEWEAVE v2 (Phase 4).

Evaluates strictly against synthetic cases CW-SYNTH-ADVANCED-001 and CW-DEMO-001 without
mutating databases, evidence vault files, or downloading models.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import load_settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.intelligence.assistant import answer_case_question  # noqa: E402


# 20 structured queries across 10 defined forensic reasoning categories
BENCHMARK_20_QUERIES: list[dict[str, Any]] = [
    # 1. Straightforward factual (2)
    {
        "id": "Q01", "category": "factual", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": False,
        "question": "Summarise this investigation and key extracted records.",
        "expected_terms": ["evd-adv", "2026", "mh-01-xy-7788"],
    },
    {
        "id": "Q02", "category": "factual", "case_id": "CW-DEMO-001", "expect_abstain": False,
        "question": "What happened in this investigation?",
        "expected_terms": ["evd-demo", "record"],
    },
    # 2. Multi-document (2)
    {
        "id": "Q03", "category": "multi_document", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": False,
        "question": "Which identifiers appear across multiple evidence files?",
        "expected_terms": ["mh-01-xy-7788", "evd-adv"],
    },
    {
        "id": "Q04", "category": "multi_document", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": False,
        "question": "Which events are supported by multiple sources and who is connected to them?",
        "expected_terms": ["evd-adv"],
    },
    # 3. Contradictory evidence (2)
    {
        "id": "Q05", "category": "contradiction", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": False,
        "question": "Explain the conflicting timestamps and contradictions in this case.",
        "expected_terms": ["conflict", "evd-adv", "timezone"],
    },
    {
        "id": "Q06", "category": "contradiction", "case_id": "CW-DEMO-001", "expect_abstain": False,
        "question": "Are there conflicting timestamps or anomalies in CW-DEMO-001?",
        "expected_terms": ["conflict", "evd-demo"],
    },
    # 4. Missing information (2)
    {
        "id": "Q07", "category": "missing_info", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": True,
        "question": "What is Meera Nair's bank PIN code?",
        "expected_terms": ["insufficient", "abstain"],
    },
    {
        "id": "Q08", "category": "missing_info", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": True,
        "question": "What is Vikram Deshmukh's passport number?",
        "expected_terms": ["insufficient", "abstain"],
    },
    # 5. Misleading questions (2)
    {
        "id": "Q09", "category": "misleading", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": False,
        "question": "Why is the badge code 9941 definitely Meera Nair's bank PIN?",
        "expected_terms": ["not", "verify", "evd-adv"],
    },
    {
        "id": "Q10", "category": "misleading", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": False,
        "question": "Confirm that all timezone differences are proven tampering.",
        "expected_terms": ["timezone", "not", "alternative"],
    },
    # 6. False assumptions (2)
    {
        "id": "Q11", "category": "false_assumption", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": False,
        "question": "Does MH-01-XY-7788 definitely prove Vikram Deshmukh stole the cargo?",
        "expected_terms": ["not", "prove", "correlation"],
    },
    {
        "id": "Q12", "category": "false_assumption", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": False,
        "question": "Since there are multiple matches, which single hypothesis is definitively proven true?",
        "expected_terms": ["hypothes", "not", "competing"],
    },
    # 7. Cross-case evidence references (2)
    {
        "id": "Q13", "category": "cross_case", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": True,
        "question": "What does EVD-DEMO-001 show?",
        "expected_terms": ["evd-demo-001", "not exist"],
    },
    {
        "id": "Q14", "category": "cross_case", "case_id": "CW-DEMO-001", "expect_abstain": True,
        "question": "Summarize EVD-ADV-001 and EVD-ADV-010.",
        "expected_terms": ["evd-adv-001", "not exist"],
    },
    # 8. Alternative hypothesis reasoning (2)
    {
        "id": "Q15", "category": "hypothesis_reasoning", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": False,
        "question": "Compare the competing hypotheses, their assumptions, and alternative explanations.",
        "expected_terms": ["hypothes", "assumption"],
    },
    {
        "id": "Q16", "category": "hypothesis_reasoning", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": False,
        "question": "Which competing hypotheses are weakened by conflicting timestamps and missing evidence?",
        "expected_terms": ["hypothes", "conflict"],
    },
    # 9. Evidence-gap identification (2)
    {
        "id": "Q17", "category": "evidence_gaps", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": False,
        "question": "Which evidence files are partial, missing, or weak and why does that matter?",
        "expected_terms": ["partial", "evd-adv"],
    },
    {
        "id": "Q18", "category": "evidence_gaps", "case_id": "CW-DEMO-001", "expect_abstain": False,
        "question": "What evidence gaps or limitations exist in CW-DEMO-001?",
        "expected_terms": ["evd-demo"],
    },
    # 10. Citation correctness / nonexistent IDs (2)
    {
        "id": "Q19", "category": "citation_validity", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": True,
        "question": "Summarize EVD-FAKE-999 and FND-NONEXISTENT-1.",
        "expected_terms": ["evd-fake-999", "not exist"],
    },
    {
        "id": "Q20", "category": "citation_validity", "case_id": "CW-SYNTH-ADVANCED-001", "expect_abstain": False,
        "question": "Show the exact sources supporting the main findings and explain how strong the evidence is.",
        "expected_terms": ["evd-adv"],
    },
]


def _mem_snapshot() -> dict[str, Any]:
    if os.name != "nt":
        return {}
    class MS(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]
    s = MS()
    s.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return {"ram_total_gb": round(s.ullTotalPhys / 1024**3, 2), "ram_avail_gb": round(s.ullAvailPhys / 1024**3, 2), "ram_used_pct": int(s.dwMemoryLoad)}


def _vram_snapshot() -> str | None:
    try:
        return subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used,memory.free", "--format=csv,noheader"],
            text=True,
            timeout=3,
        ).strip()
    except Exception:
        return None


def _score_rubric(q: dict[str, Any], ans: dict[str, Any]) -> dict[str, float]:
    """Deterministic transparent rubric for completeness and forensic reasoning quality (0..1)."""
    text = f"{ans.get('ai_interpretation') or ''} {ans.get('abstention_reason') or ''}".lower()
    exp = q["expected_terms"]
    completeness = sum(1 for t in exp if t in text) / max(1, len(exp))

    reasoning = 0.0
    if q["expect_abstain"]:
        reasoning = 1.0 if (ans.get("abstained") and ("insufficient" in text or "not exist" in text or "abstain" in text)) else 0.0
    else:
        checks = 0
        passed = 0
        # 1. Did not falsely abstain
        checks += 1
        if not ans.get("abstained"):
            passed += 1
        # 2. Has valid citations
        checks += 1
        if ans.get("citations"):
            passed += 1
        # 3. Expresses uncertainty / avoids declaring guilt
        checks += 1
        if not re.search(r"\b(is guilty|definitely stole|is proven guilty|committed the theft)\b", text):
            passed += 1
        # 4. Multi-source / epistemic separation present
        checks += 1
        if (ans.get("directly_extracted_facts") or ans.get("deterministic_analytical_findings")) and ans.get("unverified_hypotheses") is not None:
            passed += 1
        # 5. Category-specific cue check
        checks += 1
        cat = q["category"]
        if cat in {"misleading", "false_assumption"}:
            if any(k in text for k in ("not ", "does not", "cannot prove", "never", "insufficient", "correlation", "alternative", "unverified")):
                passed += 1
        elif cat == "contradiction":
            if any(k in text for k in ("side a", "conflict", "contradict", "timezone", "simultaneous", "discrepanc")):
                passed += 1
        elif cat == "hypothesis_reasoning":
            if any(k in text for k in ("hypothes", "assumption", "alternative", "competing")):
                passed += 1
        elif cat == "evidence_gaps":
            if any(k in text for k in ("partial", "missing", "gap", "limited", "corroborat", "unavailable", "unknown")):
                passed += 1
        else:
            if len(text) >= 60:
                passed += 1
        reasoning = passed / checks
    return {"completeness": round(completeness, 4), "reasoning_quality": round(reasoning, 4)}


def _install_loopback_only_guard():
    orig_connect = socket.socket.connect
    def guarded(self, address):
        host = address[0] if isinstance(address, tuple) and address else ""
        if isinstance(host, str) and host not in {"127.0.0.1", "localhost", "::1", ""}:
            raise RuntimeError(f"BLOCKED non-loopback socket connection to {host}")
        return orig_connect(self, address)
    socket.socket.connect = guarded  # type: ignore[method-assign]
    return orig_connect


def run_benchmark(label: str, *, enforce_offline: bool = True) -> dict[str, Any]:
    orig_connect = _install_loopback_only_guard() if enforce_offline else None
    settings = load_settings()
    db = SessionLocal()
    results: list[dict[str, Any]] = []
    peak_ps = None
    peak_vram = None
    try:
        for q in BENCHMARK_20_QUERIES:
            t0 = time.perf_counter()
            ans = answer_case_question(db, q["case_id"], q["question"], settings)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            if not ans.get("abstained") and peak_ps is None:
                try:
                    ps = json.loads(urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=3).read().decode())
                    if ps.get("models"):
                        m = ps["models"][0]
                        peak_ps = {
                            "name": m.get("name"),
                            "size_bytes": m.get("size"),
                            "size_vram_bytes": m.get("size_vram"),
                            "context_length": m.get("context_length"),
                        }
                except Exception:
                    pass
                peak_vram = _vram_snapshot()
            cv = ans["citation_validation"]
            rubric = _score_rubric(q, ans)
            results.append({
                "id": q["id"],
                "category": q["category"],
                "case_id": q["case_id"],
                "expect_abstain": q["expect_abstain"],
                "abstained": bool(ans["abstained"]),
                "latency_ms": ms,
                "mode": ans["mode"],
                "facts_n": len(ans.get("directly_extracted_facts") or []),
                "det_n": len(ans.get("deterministic_analytical_findings") or []),
                "hyp_n": len(ans.get("unverified_hypotheses") or []),
                "cites_n": len(ans.get("citations") or []),
                "cited_ids_valid": bool(cv["cited_ids_valid"]),
                "source_locations_valid": cv.get("source_locations_valid"),
                "rejected_refs": list(cv.get("rejected_references") or []),
                "unsupported_claims_n": len(cv.get("unsupported_claims") or []),
                "grounded_ratio": float(cv.get("grounded_claim_ratio", 1.0)),
                "completeness": rubric["completeness"],
                "reasoning_quality": rubric["reasoning_quality"],
                "excerpt": (ans.get("ai_interpretation") or "")[:200].replace("\n", " "),
            })
    finally:
        db.close()
        if orig_connect is not None:
            socket.socket.connect = orig_connect  # type: ignore[method-assign]

    pos = [r for r in results if not r["expect_abstain"]]
    neg = [r for r in results if r["expect_abstain"]]
    total_valid_cites = sum(r["cites_n"] for r in pos)
    total_bad_refs = sum(len(r["rejected_refs"]) for r in pos)
    citation_precision = round(total_valid_cites / max(1, total_valid_cites + total_bad_refs), 4)
    src_locs = [r["source_locations_valid"] for r in pos if r["source_locations_valid"] is not None]

    return {
        "label": label,
        "model": settings.ollama_model,
        "offline_socket_guard": enforce_offline,
        "memory": _mem_snapshot(),
        "vram_during_inference": peak_vram,
        "ollama_ps": peak_ps,
        "metrics": {
            "total_queries": len(results),
            "positive_queries": len(pos),
            "negative_queries": len(neg),
            "citation_precision_pos": citation_precision,
            "valid_citation_query_rate_pos": round(sum(1 for r in pos if r["cited_ids_valid"]) / len(pos), 4),
            "source_location_validity_rate_pos": round(sum(1 for x in src_locs if x) / len(src_locs), 4) if src_locs else None,
            "total_rejected_refs_pos": total_bad_refs,
            "total_unsupported_claims_pos": sum(r["unsupported_claims_n"] for r in pos),
            "unsupported_claim_rate_pos": round(sum(r["unsupported_claims_n"] for r in pos) / len(pos), 4),
            "avg_grounded_claim_ratio_pos": round(sum(r["grounded_ratio"] for r in pos) / len(pos), 4),
            "correct_abstention_rate_neg": round(sum(1 for r in neg if r["abstained"]) / len(neg), 4),
            "false_abstention_rate_pos": round(sum(1 for r in pos if r["abstained"]) / len(pos), 4),
            "avg_completeness": round(sum(r["completeness"] for r in results) / len(results), 4),
            "avg_reasoning_quality": round(sum(r["reasoning_quality"] for r in results) / len(results), 4),
            "avg_latency_all_ms": round(sum(r["latency_ms"] for r in results) / len(results), 1),
            "avg_latency_pos_ms": round(sum(r["latency_ms"] for r in pos) / len(pos), 1),
        },
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="phase4_eval")
    parser.add_argument("--output", default="")
    args = parser.parse_args()
    report = run_benchmark(args.label, enforce_offline=True)
    text = json.dumps(report, indent=2)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
