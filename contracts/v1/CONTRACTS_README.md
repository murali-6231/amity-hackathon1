# CASEWEAVE v2 — Common Integration Contracts (`contracts/v1`)

**Contract Version:** `1.0.0` (`contracts/v1`)  
**Scope:** Shared offline contract definitions between **Laptop 1 (Core Backend / Forensics / Intelligence)** and **Laptop 2 (Independent Frontend / UI / Visualization Modules)**.

Laptop 2 can build and mock completely against `contracts/v1/schemas/*.json` and `contracts/v1/examples/*.json` without needing access to Laptop 1's SQLite database, evidence vault, or live HTTP backend.

---

## 1. Versioning Rules

1. **Contract Path:** All version 1 schemas live under `contracts/v1/schemas/` with API contract version `"1.0"`.
2. **Backwards-Compatible Changes (`1.x` minor/patch):** Adding optional fields, new optional enum values (with safe fallback handling), or new endpoints never breaks existing `v1` consumers.
3. **Breaking Changes (`v2`):** Renaming/removing required fields, changing field types, or altering core error/envelope shapes requires creating `contracts/v2/`.
4. **Schema Dialect:** JSON Schema Draft `2020-12`.

---

## 2. Standard Identifier Formats

| Entity Type | Pattern | Example |
|---|---|---|
| Case | `^(CW\|CASE)-[A-Z0-9_-]{3,32}$` | `CW-SYNTH-ADVANCED-001`, `CASE-001` |
| Evidence | `^EVD-[A-Z0-9_-]{3,32}$` | `EVD-ADV-001`, `EVD-8F3A12BC` |
| Entity | `^ENT-[A-Z0-9_-]{4,36}$` | `ENT-5B14581740` |
| Event | `^EVT-[A-Z0-9_-]{6,40}$` | `EVT-EVD-ADV-001-0001` |
| Finding / Anomaly | `^FND-[A-Z0-9_-]{6,40}$` | `FND-CW-SYNTH-ADVANCED-001-002-67F4` |
| Contradiction | `^CTR-[A-Z0-9_-]{4,36}$` | `CTR-9A2B1C0D` |
| Evidence Gap / Shadow | `^GAP-[A-Z0-9_-]{4,36}$` | `GAP-3F88E1A2` |
| Hypothesis | `^HYP-[A-Z0-9_-]{4,36}$` | `HYP-77C1B20E` |
| Challenge (Devil's Advocate) | `^CHL-[A-Z0-9_-]{4,36}$` | `CHL-41F902AA` |
| Simulation (Crash Test) | `^SIM-[A-Z0-9_-]{4,36}$` | `SIM-D2048E11` |
| Review Decision | `^REV-[A-Z0-9_-]{4,36}$` | `REV-91AA02C3` |
| AuditLog | Auto-increment integer `log_id >= 1` | `42` |

---

## 3. Evidence Reference Format (`EvidenceReference`)

Every factual claim, finding, hypothesis support/contradiction link, challenge, and AI citation **must** reference traceable evidence using this structure:

```json
{
  "evidence_id": "EVD-ADV-001",
  "source_location": "line 2",
  "event_id": "EVT-EVD-ADV-001-0002",
  "excerpt": "Vehicle MH-01-XY-7788 arriving with manifest #409",
  "timestamp": "2026-12-22T09:14:22+05:30"
}
```

- `evidence_id` (required): Must match an uploaded `EvidenceFile` belonging to the active `case_id`.
- `source_location` (required): Human-verifiable offset inside the evidence file (e.g., `line 4`, `row 3`, `page 1 line 2`, `EXIF Image Header`, `pcap packet #2`, `sqlite:visits row #3`).
- `event_id` (optional): Specific `InvestigationEvent` ID if derived from a timeline event.
- Nonexistent `evidence_id` references or cross-case references are rejected by strict validation.

---

## 4. Standard Error Response Format (`ErrorResponse`)

All non-2xx HTTP errors from FastAPI follow:

```json
{
  "error": "NOT_FOUND | VALIDATION_ERROR | REQUEST_VALIDATION_ERROR | AUTHENTICATION_REQUIRED | RESOURCE_LIMIT_EXCEEDED | VAULT_INTEGRITY_ERROR | ARCHIVE_SECURITY_BLOCK | LOCAL_MODEL_UNAVAILABLE | INTERNAL_SERVER_ERROR",
  "message": "Human-readable safe summary without raw evidence leaks",
  "detail": "Optional diagnostic detail or validation path"
}
```

---

## 5. Canonical Status Values

- **Case (`Case.status`):** `"active" | "archived"`
- **Evidence (`Evidence.status`):** `"Uploaded" | "Identified" | "Processing" | "Successfully analysed" | "Partially analysed" | "Unsupported format" | "Encrypted" | "Corrupted" | "Processing failed"`
- **Finding (`Finding.verification_status`):** `"Requires verification" | "Confirmed" | "Rejected" | "Requires further examination"`
- **Severity (`Finding.severity`, `Challenge.severity`):** `"High priority" | "Medium priority" | "Requires verification" | "Low priority" | "Information"`
- **Contradiction (`Contradiction.resolution_status`):** `"unresolved" | "resolved_timezone_or_format" | "resolved_verified" | "dismissed"`
- **Evidence Gap (`EvidenceGap.impact_level` / `status`):** Impact `"high" | "medium" | "low"`, Status `"open" | "acquired_or_resolved" | "accepted_limitation"`
- **Hypothesis (`Hypothesis.status` / `assessment_level`):** Status `"active" | "investigator_confirmed" | "investigator_rejected" | "needs_verification"`; Assessment `"plausible_supported" | "weak_speculative" | "contested" | "weakened_by_contradiction" | "superseded"`
- **Challenge (`Challenge.status`):** `"open" | "investigator_acknowledged" | "mitigated" | "dismissed"`
- **Simulation (`Simulation.simulation_type`):** `"source_removal" | "timestamp_uncertainty" | "identity_uncertainty" | "hypothesis_comparison"`

---

## 6. AI Grounded Classification Rules

AI and analytical outputs **must preserve 4 distinct tiers** and never merge machine output with investigator approval:
1. `directly_extracted_facts` — Verbatim extracted records/events with `[EvidenceID | source_location]` citations.
2. `deterministic_analytical_findings` — Rule-based anomalies, cross-evidence matches, and contradiction detections.
3. `ai_interpretation` — Optional local LLM synthesis **constrained strictly to cited context**, accompanied by citation validation (`validated_citations`, `rejected_references`, `unsupported_claims`, `abstained`).
4. `unverified_hypotheses` — Co-occurrence links, pending entity resolution matches, and competing hypotheses (`is_machine_generated=true` unless explicitly reviewed by an investigator).
