"""Standalone vehicle registration regex verification script (Phase 5C staging).

Does NOT modify entity_extractor.py or any existing test file.
"""

from __future__ import annotations

import re

VEHICLE_IN_PATTERN = (
    r"(?<![A-Za-z0-9-])[A-Z]{2}[-\s]?\d{1,2}[-\s]?[A-Z]{1,2}[-\s]?\d{4}(?![A-Za-z0-9-])"
)
VEHICLE_TAG_PATTERN = (
    r"\b(?:Plate|Vehicle|Reg(?:istration)?)[:\s#-]+([A-Z0-9](?:[A-Z0-9-]{3,20}[A-Z0-9]))(?![A-Z0-9-])"
)

VEHICLE_IN_RE = re.compile(VEHICLE_IN_PATTERN)
VEHICLE_TAG_RE = re.compile(VEHICLE_TAG_PATTERN, re.I)


def valid_vehicle_reg(raw: str) -> bool:
    s = raw.strip()
    if not s or s.startswith("-") or s.endswith("-") or "--" in s:
        return False
    compact = re.sub(r"[\s-]+", "", s.upper())
    if not (5 <= len(compact) <= 12) or not compact.isalnum():
        return False
    letters = sum(1 for ch in compact if ch.isalpha())
    digits = sum(1 for ch in compact if ch.isdigit())
    return letters >= 2 and digits >= 1


def extract_vehicle_regs(text: str) -> list[str]:
    found: set[str] = set()
    for plate in VEHICLE_IN_RE.findall(text):
        if valid_vehicle_reg(plate):
            found.add(re.sub(r"[\s-]+", "", plate.upper()))
    for m in VEHICLE_TAG_RE.finditer(text):
        cand = m.group(1).strip()
        if valid_vehicle_reg(cand):
            found.add(re.sub(r"[\s-]+", "", cand.upper()))
    return sorted(found)


def main() -> int:
    bs = chr(92)
    assert bs + "(" not in VEHICLE_IN_PATTERN
    assert bs + "(" not in VEHICLE_TAG_PATTERN
    assert bs + "<" not in VEHICLE_IN_PATTERN
    assert bs + "<" not in VEHICLE_TAG_PATTERN
    assert "(?<!" in VEHICLE_IN_PATTERN
    assert "(?!" in VEHICLE_IN_PATTERN
    assert "(?:" in VEHICLE_TAG_PATTERN
    assert "(?!" in VEHICLE_TAG_PATTERN

    print("VEHICLE_IN_PATTERN repr :", repr(VEHICLE_IN_PATTERN))
    print("VEHICLE_IN_PATTERN ascii:", ascii(VEHICLE_IN_PATTERN))
    print("VEHICLE_IN_PATTERN first 5 chars + ord:", [(ch, ord(ch)) for ch in VEHICLE_IN_PATTERN[:5]])
    print("VEHICLE_IN_PATTERN backslash before '(' count:", VEHICLE_IN_PATTERN.count(bs + "("))
    print("VEHICLE_IN_PATTERN backslash before '<' count:", VEHICLE_IN_PATTERN.count(bs + "<"))

    print("VEHICLE_TAG_PATTERN repr :", repr(VEHICLE_TAG_PATTERN))
    print("VEHICLE_TAG_PATTERN ascii:", ascii(VEHICLE_TAG_PATTERN))
    idx_group = VEHICLE_TAG_PATTERN.index("([A-Z0-9]") + len("([A-Z0-9]")
    print("VEHICLE_TAG_PATTERN inner group chars + ord:", [(ch, ord(ch)) for ch in VEHICLE_TAG_PATTERN[idx_group:idx_group + 4]])
    print("VEHICLE_TAG_PATTERN backslash before '(' count:", VEHICLE_TAG_PATTERN.count(bs + "("))
    print("VEHICLE_TAG_PATTERN backslash before '<' count:", VEHICLE_TAG_PATTERN.count(bs + "<"))
    print("Note: ASCII 92 is backslash; 40='(', 63='?', 60='<', 33='!', 58=':'.")
    print()

    cases = [
        ("MH-01-XY-7788", ["MH01XY7788"]),
        ("Vehicle MH-01-XY-7788", ["MH01XY7788"]),
        ("MH01XY7788", ["MH01XY7788"]),
        ("DL-8C-1234", ["DL8C1234"]),
        ("Plate: DL-8C-1234", ["DL8C1234"]),
        ("Plate: DL-09-C-4321", ["DL09C4321"]),
        ("Reg: ABC-1234", ["ABC1234"]),
        ("KA 05 AB 1234", ["KA05AB1234"]),
        ("MH-01-XY-7788XYZ", []),
        ("MH-01-XY-7788xyz", []),
        ("Vehicle MH-01-XY-7788XYZ", []),
        ("MH-01-XY-7788-EXTRA", []),
        ("Vehicle MH-01-XY-7788-EXTRA", []),
        ("Vehicle MH-01-XY- arrived", []),
        ("Vehicle MH-01- departed", []),
        ("Reg: 1234567", []),
        ("Vehicle arrived late", []),
    ]

    passed = 0
    for idx, (sample, expected) in enumerate(cases, start=1):
        got = extract_vehicle_regs(sample)
        ok = got == expected
        if ok:
            passed += 1
        print(f"{idx:02d}. {'PASS' if ok else 'FAIL'} | {sample!r} -> got={got} expected={expected}")

    print(f"\nTOTAL: {passed}/{len(cases)} passed")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
