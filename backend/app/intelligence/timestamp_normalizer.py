"""Timestamp parsing and timezone-preserving normalization for CASEWEAVE v2."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime


TZ_ABBREV_OFFSETS: dict[str, str] = {
    "UTC": "+00:00",
    "GMT": "+00:00",
    "Z": "+00:00",
    "IST": "+05:30",
    "NPT": "+05:45",
    "PKT": "+05:00",
    "SGT": "+08:00",
    "JST": "+09:00",
    "AEST": "+10:00",
    "AEDT": "+11:00",
    "NZST": "+12:00",
    "NZDT": "+13:00",
    "EST": "-05:00",
    "EDT": "-04:00",
    "CST": "-06:00",
    "CDT": "-05:00",
    "MST": "-07:00",
    "MDT": "-06:00",
    "PST": "-08:00",
    "PDT": "-07:00",
    "AKST": "-09:00",
    "AKDT": "-08:00",
    "HST": "-10:00",
    "CET": "+01:00",
    "CEST": "+02:00",
}

AMBIGUOUS_TZ_NOTES: dict[str, str] = {
    "IST": "Timezone abbreviation 'IST' can denote multiple zones (defaulted to +05:30 India Standard Time); verify source locale.",
    "CST": "Timezone abbreviation 'CST' is ambiguous internationally (defaulted to -06:00 Central Standard Time); verify source locale.",
}

APPROX_PREFIX_RE = re.compile(
    r"^(?:(?:approx(?:imately)?\.?|about|around|circa|ca\.?|c\.|est(?:imated)?\.?|roughly|near)\s+|~\s*)",
    re.I,
)
NUMERIC_DM_RE = re.compile(r"^(\d{1,2})([/-])(\d{1,2})\2(\d{2,4})(?=$|[\s,])")

EXPLICIT_FORMATS: list[tuple[str, str]] = [
    ("%Y-%m-%dT%H:%M:%S.%f%z", "second"),
    ("%Y-%m-%dT%H:%M:%S%z", "second"),
    ("%Y-%m-%d %H:%M:%S%z", "second"),
    ("%Y-%m-%dT%H:%M:%S.%f", "second"),
    ("%Y-%m-%dT%H:%M:%S", "second"),
    ("%Y-%m-%d %H:%M:%S", "second"),
    ("%Y-%m-%d %H:%M", "minute"),
    ("%Y/%m/%d %H:%M:%S", "second"),
    ("%Y/%m/%d %H:%M", "minute"),
    ("%Y:%m:%d %H:%M:%S", "second"),
    ("%d/%m/%Y %H:%M:%S", "second"),
    ("%d/%m/%Y %H:%M", "minute"),
    ("%d/%m/%y %H:%M:%S", "second"),
    ("%d/%m/%y %H:%M", "minute"),
    ("%d-%m-%Y %H:%M:%S", "second"),
    ("%d-%m-%Y %H:%M", "minute"),
    ("%m/%d/%Y %H:%M:%S", "second"),
    ("%m/%d/%Y %H:%M", "minute"),
    ("%d/%m/%Y, %I:%M:%S %p", "second"),
    ("%d/%m/%Y, %I:%M %p", "minute"),
    ("%d/%m/%y, %I:%M:%S %p", "second"),
    ("%d/%m/%y, %I:%M %p", "minute"),
    ("%d/%m/%Y, %H:%M:%S", "second"),
    ("%d/%m/%Y, %H:%M", "minute"),
    ("%d/%m/%y, %H:%M:%S", "second"),
    ("%d/%m/%y, %H:%M", "minute"),
    ("%m/%d/%y, %I:%M %p", "minute"),
    ("%m/%d/%Y, %I:%M %p", "minute"),
    ("%d/%b/%Y:%H:%M:%S %z", "second"),  # Apache/Nginx combined log format!
    ("%Y%m%dT%H%M%S%z", "second"),
    ("%Y%m%dT%H%M%S", "second"),
    ("%Y-%m-%d", "day"),
    ("%Y/%m/%d", "day"),
    ("%Y.%m.%d", "day"),
    ("%d-%m-%Y", "day"),
    ("%d/%m/%Y", "day"),
    ("%m/%d/%Y", "day"),
    ("%d %b %Y", "day"),
    ("%d %B %Y", "day"),
    ("%b %d, %Y", "day"),
    ("%B %d, %Y", "day"),
]

WEBKIT_EPOCH = datetime(1601, 1, 1, tzinfo=timezone.utc)
COCOA_EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc)


@dataclass
class NormalizedTimestamp:
    original: str | None
    normalized_iso: str | None
    sort_key: str
    timezone_info: str = "UNKNOWN"
    precision: str = "unknown"
    is_missing: bool = False
    warnings: list[str] = field(default_factory=list)
    utc_iso: str | None = None
    certainty: str = "missing"
    is_approximate: bool = False
    is_ambiguous_date_order: bool = False


def _format_tz_offset(dt: datetime) -> str:
    offset = dt.utcoffset()
    if offset is None:
        return "UNKNOWN"
    total_minutes = int(offset.total_seconds() // 60)
    if total_minutes == 0:
        return "UTC (+00:00)"
    sign = "+" if total_minutes >= 0 else "-"
    total_minutes = abs(total_minutes)
    hours, minutes = divmod(total_minutes, 60)
    return f"{sign}{hours:02d}:{minutes:02d}"


def _build_parsed(
    raw_str: str,
    dt: datetime,
    precision: str,
    warnings: list[str],
    *,
    is_approximate: bool = False,
    is_ambiguous_date_order: bool = False,
) -> NormalizedTimestamp:
    out_warnings = list(warnings)
    if precision == "day":
        out_warnings.append("Date-only timestamp; time-of-day not recorded (00:00:00 is a sort placeholder only).")
    if dt.tzinfo is not None:
        utc_dt = dt.astimezone(timezone.utc)
        tz_label = _format_tz_offset(dt)
        utc_iso = None if precision == "day" else utc_dt.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        sort_key = utc_dt.strftime("%Y-%m-%dT%H:%M:%S")
        certainty = "approximate_or_inferred" if is_approximate else ("date_only" if precision == "day" else "exact_known_tz")
        return NormalizedTimestamp(
            raw_str,
            dt.replace(microsecond=0).isoformat(),
            sort_key,
            tz_label,
            precision,
            False,
            out_warnings,
            utc_iso=utc_iso,
            certainty=certainty,
            is_approximate=is_approximate,
            is_ambiguous_date_order=is_ambiguous_date_order,
        )
    out_warnings.append("Timezone missing in source timestamp; marked UNKNOWN.")
    certainty = "approximate_or_inferred" if is_approximate else ("date_only" if precision == "day" else "exact_unknown_tz")
    return NormalizedTimestamp(
        raw_str,
        dt.replace(microsecond=0).isoformat(),
        dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "UNKNOWN",
        precision,
        False,
        out_warnings,
        utc_iso=None,
        certainty=certainty,
        is_approximate=is_approximate,
        is_ambiguous_date_order=is_ambiguous_date_order,
    )


def apply_media_offset(
    base_ts_raw: str | int | float | None,
    offset_seconds: float,
    *,
    default_year: int | None = None,
) -> NormalizedTimestamp:
    """Apply a relative media offset (seconds) to a base container/tag timestamp without inventing missing clocks."""
    off = round(float(offset_seconds), 2)
    base = normalize_timestamp(base_ts_raw, default_year=default_year)
    if base.is_missing or not base.normalized_iso or base.precision == "day":
        return NormalizedTimestamp(
            original=f"{base.original} (+{off:.2f}s offset)" if base.original else None,
            normalized_iso=None,
            sort_key="9999-99-99T99:99:99",
            timezone_info="UNKNOWN",
            precision="unknown",
            is_missing=True,
            warnings=list(base.warnings) + [f"No recording base timestamp; relative media offset (+{off:.2f}s) preserved only."],
            utc_iso=None,
            certainty="missing",
            is_approximate=False,
        )
    if off < 0:
        return NormalizedTimestamp(
            original=base.original,
            normalized_iso=None,
            sort_key="9999-99-99T99:99:99",
            timezone_info=base.timezone_info,
            precision="unknown",
            is_missing=True,
            warnings=list(base.warnings) + [f"Invalid negative media offset ({off:.2f}s); timestamp not shifted."],
            utc_iso=None,
            certainty="missing",
            is_approximate=False,
        )
    dt = datetime.fromisoformat(base.normalized_iso.replace("Z", "+00:00")) + timedelta(seconds=off)
    warns = [w for w in base.warnings if "Timezone missing" not in w]
    warns.append(f"Derived by adding relative media offset (+{off:.2f}s) to container/tag timestamp; verify recording clock accuracy.")
    return _build_parsed(
        f"{base.original} (+{off:.2f}s offset)",
        dt,
        "second",
        warns,
        is_approximate=True,
    )


def normalize_timestamp(raw_value: str | int | float | None, *, default_year: int | None = None, cocoa_hint: bool = False) -> NormalizedTimestamp:
    if raw_value is None:
        return NormalizedTimestamp(None, None, "9999-99-99T99:99:99", is_missing=True, certainty="missing")

    raw_str = str(raw_value).strip()
    if not raw_str or raw_str.lower() in {"null", "none", "n/a", "na", "-", "unknown"}:
        return NormalizedTimestamp(raw_str or None, None, "9999-99-99T99:99:99", is_missing=True, certainty="missing")

    # Numeric timestamps: Cocoa (2001 epoch), Unix s/ms/us, Chromium WebKit (1601 epoch)
    if re.fullmatch(r"\d+(?:\.\d+)?", raw_str):
        try:
            num = float(raw_str)
            int_part = raw_str.split(".")[0]
            if cocoa_hint and 100_000_000 <= num <= 1_500_000_000:
                dt = COCOA_EPOCH + timedelta(seconds=num)
                iso = dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
                return NormalizedTimestamp(raw_str, iso, dt.strftime("%Y-%m-%dT%H:%M:%S"), "UTC (+00:00)", "second", utc_iso=iso, certainty="exact_known_tz")
            if cocoa_hint and num > 100_000_000_000_000_000:
                dt = COCOA_EPOCH + timedelta(seconds=num / 1e9)
                iso = dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
                return NormalizedTimestamp(raw_str, iso, dt.strftime("%Y-%m-%dT%H:%M:%S"), "UTC (+00:00)", "second", utc_iso=iso, certainty="exact_known_tz")
            if len(int_part) >= 16 and num > 11_000_000_000_000_000:
                dt = WEBKIT_EPOCH + timedelta(microseconds=num)
                iso = dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
                return NormalizedTimestamp(raw_str, iso, dt.strftime("%Y-%m-%dT%H:%M:%S"), "UTC (+00:00)", "second", utc_iso=iso, certainty="exact_known_tz")
            if len(int_part) == 16:
                dt = datetime.fromtimestamp(num / 1_000_000.0, tz=timezone.utc)
                iso = dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
                return NormalizedTimestamp(raw_str, iso, dt.strftime("%Y-%m-%dT%H:%M:%S"), "UTC (+00:00)", "second", utc_iso=iso, certainty="exact_known_tz")
            if len(int_part) == 13:
                dt = datetime.fromtimestamp(num / 1000.0, tz=timezone.utc)
                iso = dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
                return NormalizedTimestamp(raw_str, iso, dt.strftime("%Y-%m-%dT%H:%M:%S"), "UTC (+00:00)", "second", utc_iso=iso, certainty="exact_known_tz")
            if len(int_part) == 10 and 946684800 <= num <= 4102444800:
                dt = datetime.fromtimestamp(num, tz=timezone.utc)
                iso = dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
                return NormalizedTimestamp(raw_str, iso, dt.strftime("%Y-%m-%dT%H:%M:%S"), "UTC (+00:00)", "second", utc_iso=iso, certainty="exact_known_tz")
        except Exception:
            pass

    cleaned = raw_str.replace("\u202f", " ").replace("\u00a0", " ").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    warnings: list[str] = []
    is_approx = False

    approx_m = APPROX_PREFIX_RE.match(cleaned)
    if approx_m:
        is_approx = True
        cleaned = cleaned[approx_m.end():].strip()
        warnings.append("Approximate timestamp indicator detected in source; exact time not established.")

    tz_pattern = r"\s+(" + "|".join(re.escape(k) for k in sorted(TZ_ABBREV_OFFSETS.keys(), key=len, reverse=True)) + r")$"
    tz_match = re.search(tz_pattern, cleaned, re.I)
    if tz_match:
        abbr = tz_match.group(1).upper()
        offset_str = TZ_ABBREV_OFFSETS.get(abbr)
        if offset_str:
            cleaned = f"{cleaned[: tz_match.start()].strip()}{offset_str}"
            if abbr in AMBIGUOUS_TZ_NOTES:
                warnings.append(AMBIGUOUS_TZ_NOTES[abbr])

    if cleaned.endswith("Z") and re.search(r"\dZ$", cleaned):
        cleaned = cleaned[:-1] + "+00:00"

    try:
        dt = datetime.fromisoformat(cleaned)
        precision = "day" if len(cleaned) <= 10 else ("minute" if re.search(r"[T ]\d{2}:\d{2}(?:[+-]\d{2}:?\d{2})?$", cleaned) else "second")
        return _build_parsed(raw_str, dt, precision, warnings, is_approximate=is_approx)
    except Exception:
        pass

    if any(day in cleaned[:10] for day in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")) or re.search(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b", cleaned):
        try:
            dt = parsedate_to_datetime(cleaned)
            return _build_parsed(raw_str, dt, "second", warnings, is_approximate=is_approx)
        except Exception:
            pass

    for fmt, precision in EXPLICIT_FORMATS:
        try:
            dt = datetime.strptime(cleaned, fmt)
            ambig_order = False
            if fmt.startswith(("%d/%m", "%d-%m")):
                dm = NUMERIC_DM_RE.match(cleaned)
                if dm:
                    p1, p2 = int(dm.group(1)), int(dm.group(3))
                    if 1 <= p1 <= 12 and 1 <= p2 <= 12 and p1 != p2:
                        ambig_order = True
                        warnings.append("Ambiguous numeric date order (both day and month <= 12); parsed as DD/MM.")
            return _build_parsed(raw_str, dt, precision, warnings, is_approximate=is_approx, is_ambiguous_date_order=ambig_order)
        except ValueError:
            continue

    syslog_m = re.match(r"^([A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})", cleaned)
    if syslog_m:
        year = default_year or datetime.now(timezone.utc).year
        try:
            dt = datetime.strptime(f"{year} {syslog_m.group(1)}", "%Y %b %d %H:%M:%S")
            warnings.append(f"Year inferred from local context ({year}); timezone UNKNOWN.")
            return NormalizedTimestamp(
                raw_str,
                dt.isoformat(),
                dt.strftime("%Y-%m-%dT%H:%M:%S"),
                "UNKNOWN",
                "second",
                False,
                warnings=warnings,
                utc_iso=None,
                certainty="approximate_or_inferred",
                is_approximate=True,
            )
        except ValueError:
            pass

    if is_approx:
        warnings.append(f"Approximate time expression preserved as raw text without inventing a date or exact time: '{raw_str[:64]}'.")
        return NormalizedTimestamp(
            raw_str,
            None,
            "9999-99-99T99:99:99",
            "UNKNOWN",
            "unknown",
            is_missing=True,
            warnings=warnings,
            utc_iso=None,
            certainty="approximate_or_inferred",
            is_approximate=True,
        )

    return NormalizedTimestamp(
        raw_str,
        None,
        "9999-99-99T99:99:99",
        "UNKNOWN",
        "unknown",
        is_missing=True,
        warnings=[f"Unparsed timestamp format preserved as raw text: '{raw_str[:64]}'."],
        utc_iso=None,
        certainty="missing",
    )
