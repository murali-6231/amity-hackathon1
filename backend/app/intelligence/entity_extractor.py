"""Entity extraction and human-verified entity resolution for CASEWEAVE v2."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher


EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,15}\b")
URL_RE = re.compile(r"\b(?:https?|ftp)://[^\s<>'\"\)\]]+", re.I)
IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
IPV6_RE = re.compile(r"(?<![A-Za-z0-9:])(?:[0-9a-fA-F]{1,4}:){2,7}[0-9a-fA-F]{1,4}(?![A-Za-z0-9:])")
MAC_RE = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\b", re.I)
PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{3,5}\)?[-.\s]?)\d{3,5}[-.\s]?\d{4}\b")
IMEI_RE = re.compile(r"\b(?:IMEI|Device[_\s-]?ID|DevID|Serial)[:\s#-]*([A-Za-z0-9-]{6,24})\b", re.I)
ACCOUNT_RE = re.compile(r"\b(?:ACCT|ACC|USER|BADGE|CUST|CASE-ID)[:\s#-]*([A-Za-z0-9_-]{4,24})\b", re.I)
VEHICLE_IN_RE = re.compile(
    r"(?<![A-Za-z0-9-])[A-Z]{2}[-\s]?\d{1,2}[-\s]?[A-Z]{1,2}[-\s]?\d{4}(?![A-Za-z0-9-])"
)
VEHICLE_TAG_RE = re.compile(
    r"\b(?:Plate|Vehicle|Reg(?:istration)?)[:\s#-]+([A-Z0-9](?:[A-Z0-9-]{3,20}[A-Z0-9]))(?![A-Z0-9-])",
    re.I,
)
COORD_RE = re.compile(r"\b(-?\d{1,2}\.\d{3,7})\s*,\s*(-?\d{1,3}\.\d{3,7})\b")
HANDLE_RE = re.compile(r"(?<![A-Za-z0-9._%+-])@([A-Za-z0-9_.-]{3,32})\b")
TITLE_PERSON_RE = re.compile(
    r"\b(?:Mr|Mrs|Ms|Dr|Det|Inspector|Officer|Guard|Suspect|Witness|Driver|From|To|Sender|Caller|Receiver)\.?\s+([A-Z][a-z]{2,20}(?:\s+[A-Z][a-z]{2,20}){0,2})\b"
)
INITIAL_SURNAME_RE = re.compile(r"\b([A-Z]\.\s+[A-Z][a-z]{2,20})\b")
CONTEXT_PERSON_RE = re.compile(
    r"\b(?:with|called|met|from|to|by|contacted|suspect|guard|driver|named)\s+([A-Z][a-z]{2,20}\s+[A-Z][a-z]{2,20})\b"
)
POSSESSIVE_PERSON_RE = re.compile(
    r"(?<![A-Za-z])([A-Z][a-z]{2,20}\s+[A-Z][a-z]{2,20})['\u2019]s\s+"
    r"(?:phone|mobile|number|car|van|truck|vehicle|badge|account|email|laptop|tablet|device|handset|"
    r"bag|wallet|house|home|office|key|keys|card|id|statement|alibi|call|message|text|voice|"
    r"location|shift|name|brother|sister|wife|husband|father|mother|partner|driver|manager|colleague|friend)\b"
)
ORG_SUFFIX_RE = re.compile(
    r"\b((?:[A-Z][A-Za-z0-9&.-]{1,24}\s+){1,4}"
    r"(?:Pvt\.?\s+Ltd\.?|Private\s+Limited|Limited|Ltd\.?|LLP|LLC|Inc\.?|Corp\.?|Corporation|"
    r"Logistics|Freight|Industries|Holdings|Technologies|Systems|Bank|University|Hospital|"
    r"Authority|Ministry|Department|Police))\b"
)
ORG_LEADING_SKIP = {
    "The", "This", "That", "At", "In", "Of", "From", "To", "For", "With", "Near", "Via", "And", "Or",
    "By", "On", "As", "Per", "Routine", "External", "Internal", "Local", "Synthetic", "New", "Old",
}
ADDRESS_LOC_RE = re.compile(
    r"\b(\d{1,5}\s+(?:[A-Z][a-zA-Z0-9.-]{1,20}\s+){1,3}(?:Road|Rd\.?|Street|St\.?|Avenue|Ave\.?|Lane|Ln\.?|Marg|Boulevard|Blvd\.?|Highway|Nagar|Colony)|"
    r"(?:[A-Z][a-z]{2,20}\s+){1,2}(?:Port(?:\s+Gate\s+\d+|\s+Pier\s+\d+|\s+Yard)?|Airport|Railway\s+Station|Terminal\s+\d+|Pier\s+\d+|Gate\s+\d+|Depot|Warehouse|Road|Street|Avenue|Lane|Marg|Boulevard|Highway))\b"
)
LOC_LEADING_SKIP = {"At", "Near", "From", "To", "In", "The", "Via", "Past", "Inside", "Outside", "Leaving", "Entering", "Toward", "Towards", "Synthetic"}

_TRANSCRIPT_ACTION_VERBS = (
    r"met|called|contacted|visited|drove|arrived|left|departed|delivered|entered|exited|"
    r"spoke|said|told|reported|texted|emailed|paid|received|picked|dropped|used|walked|"
    r"ran|confirmed|denied|claimed|stated|signed|unlocked|opened|closed|was|were"
)
_TRANSCRIPT_OPTIONAL_ADVERB = (
    r"(?:(?:never|always|also|later|then|still|already|just|only|reportedly|allegedly|apparently|probably)\s+)?"
)
_TRANSCRIPT_PERSON_PAIR = r"[A-Z][a-z]{2,20}\s+[A-Z][a-z]{2,20}"
TRANSCRIPT_SUBJECT_PERSON_RE = re.compile(
    rf"(?<![A-Za-z])({_TRANSCRIPT_PERSON_PAIR})(?:,\s+{_TRANSCRIPT_PERSON_PAIR},?(?:\s+and\s+{_TRANSCRIPT_PERSON_PAIR})?|\s+and\s+{_TRANSCRIPT_PERSON_PAIR})?\s+{_TRANSCRIPT_OPTIONAL_ADVERB}(?:{_TRANSCRIPT_ACTION_VERBS})\b"
)
TRANSCRIPT_LIST_SECOND_PERSON_RE = re.compile(
    rf"(?<![A-Za-z]){_TRANSCRIPT_PERSON_PAIR},\s+({_TRANSCRIPT_PERSON_PAIR}),?\s+and\s+{_TRANSCRIPT_PERSON_PAIR}\s+{_TRANSCRIPT_OPTIONAL_ADVERB}(?:{_TRANSCRIPT_ACTION_VERBS})\b"
)
TRANSCRIPT_AND_PERSON_RE = re.compile(
    rf"(?<![A-Za-z]){_TRANSCRIPT_PERSON_PAIR}(?:,\s+{_TRANSCRIPT_PERSON_PAIR},?)?\s+and\s+({_TRANSCRIPT_PERSON_PAIR})\s+{_TRANSCRIPT_OPTIONAL_ADVERB}(?:{_TRANSCRIPT_ACTION_VERBS})\b"
)

STOP_PERSON_WORDS = {
    "Mall", "Road", "Street", "Plaza", "Tower", "North", "South", "East", "West",
    "Central", "Parking", "Unknown", "Synthetic", "Report", "Sector", "Gate",
    "Routine", "Normal", "Standard", "General", "Default", "Pending", "Sample",
    "Status", "Update", "Record", "Message", "Summary", "Note", "Shift",
    "Morning", "Evening", "Night", "Afternoon", "System", "Admin", "Staff",
    "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December", "Monday", "Tuesday",
    "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
}

GENERIC_NON_ENTITY_TOKENS = {
    "routine", "normal", "standard", "regular", "local", "remote", "unknown", "other", "none",
    "null", "na", "n/a", "active", "inactive", "pending", "manual", "auto", "default",
    "granted", "denied", "failed", "blocked", "rejected", "approved", "verified", "unverified",
    "reader", "scanner", "device", "shift", "night", "morning", "evening", "afternoon", "daily",
    "staff", "user", "admin", "guest", "system", "anonymous", "test", "sample", "general",
    "note", "notes", "comment", "summary", "status", "record", "entry", "item", "file",
}

NON_PERSON_TRANSCRIPT_WORDS = STOP_PERSON_WORDS | {
    "Dispatch", "Alert", "Morning", "Evening", "Night", "Afternoon", "Today", "Yesterday", "Tomorrow",
    "Mumbai", "Pune", "Delhi", "Kolkata", "Chennai", "Bengaluru", "Hyderabad", "Kathmandu", "Pokhara",
    "Port", "Dock", "Yard", "Depot", "Warehouse", "Office", "Terminal", "Station", "Airport",
    "Building", "Floor", "Room", "Door", "Camera", "Recording", "Audio", "Video", "Clip", "Note",
    "Memo", "Message", "Transcript", "Spoken", "File", "System", "Server", "Network", "Device",
    "Phone", "Mobile", "Vehicle", "Truck", "Van", "Car", "Driver", "Guard", "Officer", "Inspector",
    "Detective", "Det", "Security", "Police", "Manager", "Shift", "Delivery", "Package", "Shipment",
    "Cargo", "Freight", "Manifest", "Invoice", "Order", "Amount", "Payment", "Account", "Badge",
    "Access", "Code", "Call", "Log", "Logs", "Entry", "Exit", "Status", "Error", "Warning", "Notice",
    "Update", "Brief", "Summary", "Case", "Investigation", "Evidence", "Witness", "Suspect", "Time",
    "Date", "The", "This", "That", "There", "Here", "When", "Where", "What", "Which", "After",
    "Before", "During", "Until", "While", "Near", "From", "Into", "With", "Without", "About",
    "Over", "Under", "Both", "Someone", "Anyone", "Nobody", "Everyone", "Subject", "Sender",
    "Caller", "Receiver", "Customer", "Client", "Partner", "Vendor", "Courier", "Main", "Front",
    "Back", "Side", "Upper", "Lower", "First", "Second", "Third", "Last", "Next", "Same", "Local",
    "Offline", "Online", "Channel", "Track", "Stream", "Control", "Center", "Centre",
    "Then", "Later", "However", "Actually", "Maybe", "Also", "Because", "Since", "Only",
    "Even", "Still", "Again", "Otherwise", "Meanwhile", "Suddenly", "Finally", "Soon",
    "Perhaps", "Really", "Simply", "Always", "Never", "Sometimes", "Already", "Just",
    "Often", "Usually", "Definitely", "Probably", "Apparently", "Reportedly", "Allegedly",
    "Yes", "Well", "Now", "Wait", "Okay", "Alright", "Please", "Sorry", "Thanks", "Thank",
    "Hello", "Great", "Sure", "Right", "Left", "Every", "Some", "Many", "Most", "Much",
    "Other", "Another", "Several", "Each", "Either", "Neither", "Such", "Very", "Quite",
    "Rather", "Sedan", "Hatchback", "Pickup", "Bike", "Scooter", "Cycle", "Bus", "Taxi",
    "Cab", "Auto", "Ship", "Boat", "Train", "Flight", "Plane", "Container", "Bay", "Zone",
    "Area", "Block", "Wing", "Lot", "Deck", "Pier", "Wharf", "Berth", "Booth", "Tank",
    "Pump", "Alarm", "Light", "Traffic", "Rain", "Weather", "Power", "Supply", "Fuel",
    "Cash", "Box", "Bank", "Transfer", "Final", "Thread", "Supervisor", "Keeper", "Storage",
    "Unit", "Toll", "Loading", "Footage", "Form", "Customs", "Shipping", "Duty", "Entrance",
    "Lobby", "Hall", "Stairs", "Roof", "Fence", "Wall", "Avenue", "Highway", "Bridge",
    "Check", "Checkpoint", "Black", "White", "Red", "Blue", "Yellow", "Silver", "Grey",
    "Gray", "Dark", "Heavy", "Large", "Small", "Old", "New", "Open", "Closed", "High",
    "Low", "Empty", "Full", "Routine", "Normal", "Standard", "Special", "Urgent",
    "Emergency", "Fire", "Medical", "Ambulance", "Patrol", "Backup", "External", "Internal",
    "Private", "Public", "Official", "Annual", "Monthly", "Weekly", "Daily", "Early",
    "Late", "Midnight", "Noon", "Dusk", "Week", "Month", "Year", "Hour", "Minute", "Second",
    "Department", "Division", "Bureau", "Agency", "Company", "Limited",
}


@dataclass
class ExtractedEntityRef:
    entity_type: str
    value: str
    normalized_value: str
    display_label: str
    source_field: str = "text"
    metadata: dict = field(default_factory=dict)


def normalize_phone(raw: str) -> str:
    clean = raw.strip()
    digits = re.sub(r"\D", "", clean)
    if not digits:
        return ""
    if clean.startswith("+"):
        return f"+{digits}"
    if len(digits) > 10 and digits.startswith(("91", "1", "44")):
        return f"+{digits}"
    return digits


def normalize_entity_value(entity_type: str, value: str) -> str:
    clean = value.strip()
    if entity_type == "phone":
        return normalize_phone(clean)
    if entity_type in {"email", "username", "url"}:
        return clean.lower().rstrip(".,;:)")
    if entity_type == "vehicle_reg":
        return re.sub(r"[\s-]+", "", clean.upper())
    if entity_type == "device_id":
        return clean.upper()
    return re.sub(r"\s+", " ", clean).strip().lower()


def _valid_ipv4(ip_str: str) -> bool:
    try:
        ipaddress.IPv4Address(ip_str)
        return True
    except Exception:
        return False


def _valid_ipv6(ip_str: str) -> bool:
    if ip_str.count(":") < 2 or re.fullmatch(r"\d{1,2}:\d{2}:\d{2}", ip_str):
        return False
    try:
        ipaddress.IPv6Address(ip_str)
        return True
    except Exception:
        return False


def _valid_vehicle_reg(raw: str) -> bool:
    """Validate vehicle registration strings and reject truncated/word-only false matches."""
    s = raw.strip()
    if not s or s.startswith("-") or s.endswith("-") or "--" in s:
        return False
    compact = re.sub(r"[\s-]+", "", s.upper())
    if not (5 <= len(compact) <= 12) or not compact.isalnum():
        return False
    letters = sum(1 for ch in compact if ch.isalpha())
    digits = sum(1 for ch in compact if ch.isdigit())
    return letters >= 2 and digits >= 1


def _valid_phone(raw: str) -> bool:
    s = raw.strip()
    digits = re.sub(r"\D", "", s)
    if not (10 <= len(digits) <= 15):
        return False
    if len(set(digits)) <= 2:
        return False
    if s.startswith(("202", "199")) and "-" in s and len(digits) == 8:
        return False
    # Reject bare unbroken 14-15 digit numbers (typical IMEIs/serials lacking phone formatting)
    if s.isdigit() and len(s) >= 14:
        return False
    # Reject bare 10-digit or 13-digit Unix epoch timestamps (e.g., 1797770700 or 1797770700000)
    if s.isdigit():
        num = int(s)
        if (len(s) == 10 and 1_500_000_000 <= num <= 2_100_000_000) or (
            len(s) == 13 and 1_500_000_000_000 <= num <= 2_100_000_000_000
        ):
            return False
    return True


def _make_excerpt(text: str, start: int, end: int, radius: int = 55) -> str:
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    return re.sub(r"\s+", " ", text[lo:hi]).strip()[:200]


def _clean_leading_words(phrase: str, skip_words: set[str]) -> str:
    parts = phrase.strip().split()
    while len(parts) > 1 and parts[0].strip(".,;:") in skip_words:
        parts.pop(0)
    return " ".join(parts).strip()


def _valid_org_candidate(cand: str) -> bool:
    parts = cand.strip().split()
    if len(parts) < 2 or len(parts) > 6:
        return False
    if parts[0].lower() in {"mr", "mrs", "ms", "dr", "inspector", "officer", "guard"}:
        return False
    return True


def classify_entity_epistemic_state(
    entity_type: str,
    original_value: str,
    normalized_value: str,
    meta: dict,
    *,
    has_confirmed_match: bool = False,
    has_pending_match: bool = False,
) -> dict:
    """Classify entity epistemic state honestly without fabricating confidence percentages."""
    origin = str(meta.get("origin") or "direct_source")
    if has_confirmed_match:
        return {
            "epistemic_class": "investigator_verified",
            "verification_status": "investigator_verified",
            "confidence": None,
            "confidence_basis": "investigator_verified",
        }
    if origin == "ai_inferred":
        return {
            "epistemic_class": "ai_inferred",
            "verification_status": "requires_verification",
            "confidence": None,
            "confidence_basis": None,
        }
    if origin == "machine_transcript" or meta.get("requires_human_verification"):
        return {
            "epistemic_class": "unverified_match",
            "verification_status": "requires_verification",
            "confidence": None,
            "confidence_basis": None,
        }
    if has_pending_match:
        return {
            "epistemic_class": "unverified_match",
            "verification_status": "requires_verification",
            "confidence": None,
            "confidence_basis": None,
        }
    was_normalized = bool(normalized_value) and normalized_value != original_value.strip()
    if was_normalized:
        return {
            "epistemic_class": "deterministically_normalized",
            "verification_status": "unverified_direct",
            "confidence": None,
            "confidence_basis": None,
        }
    return {
        "epistemic_class": "directly_extracted",
        "verification_status": "unverified_direct",
        "confidence": None,
        "confidence_basis": None,
    }


def extract_entities_from_text(
    text: str,
    *,
    structured_hints: dict[str, str] | None = None,
    max_chars: int = 120_000,
) -> list[ExtractedEntityRef]:
    results: dict[tuple[str, str], ExtractedEntityRef] = {}

    def add(entity_type: str, value: str, source_field: str = "text", meta: dict | None = None) -> None:
        val = value.strip()
        if not val or len(val) > 220:
            return
        norm = normalize_entity_value(entity_type, val)
        if not norm:
            return
        key = (entity_type, norm)
        if key not in results:
            m_out = dict(meta or {})
            m_out.setdefault("origin", "direct_source")
            m_out.setdefault("extraction_method", source_field)
            m_out.setdefault("original_value", val)
            m_out.setdefault("requires_human_verification", m_out.get("origin") == "machine_transcript")
            results[key] = ExtractedEntityRef(entity_type, val, norm, val, source_field, m_out)

    if structured_hints:
        free_text_note_markers = ("note", "notes", "comment", "comments", "desc", "description", "remark", "remarks", "summary", "reason", "message")
        for field_name, raw_val in structured_hints.items():
            if not raw_val:
                continue
            val = str(raw_val).strip()
            if not val or val.lower() in {"unknown", "n/a", "none", "null", "-"}:
                continue
            lf = field_name.lower()
            is_note_field = any(re.search(rf"(?:^|[_-]){mk}(?:$|[_-])", lf) for mk in free_text_note_markers)
            if is_note_field:
                continue
            val_words = [w.strip(".,;:") for w in val.split() if w.strip(".,;:")]
            is_single_generic = len(val_words) == 1 and val_words[0].lower() in GENERIC_NON_ENTITY_TOKENS
            is_all_generic_phrase = bool(val_words) and all(w.lower() in GENERIC_NON_ENTITY_TOKENS for w in val_words) and not re.search(r"\d", val)
            if any(k in lf for k in ("phone", "caller", "callee", "msisdn", "mobile")) and re.search(r"\d{7,}", val):
                add("phone" if _valid_phone(val) else "account_id", val, field_name)
            elif any(k in lf for k in ("sender", "receiver", "from", "to", "author", "speaker", "person", "contact", "suspect", "witness", "name")):
                if "@" in val and EMAIL_RE.search(val):
                    for em in EMAIL_RE.findall(val):
                        add("email", em, field_name)
                    name_part = val.split("<")[0].strip().strip('"')
                    if name_part and "@" not in name_part and len(name_part) >= 3:
                        add("person", name_part, field_name)
                elif re.fullmatch(r"[\d+\-\s()]{7,20}", val) and _valid_phone(val):
                    add("phone", val, field_name)
                elif len(val) >= 2 and not val.isdigit() and not is_single_generic and not is_all_generic_phrase:
                    add("person", val, field_name)
            elif any(k in lf for k in ("imei", "device", "mac", "serial", "handset", "computer", "workstation")):
                if any(re.search(rf"(?:^|[_-]){sk}(?:$|[_-])", lf) for sk in ("status", "type", "state", "mode", "role", "category", "kind")):
                    continue
                # Reject plain English descriptive phrases / single generic tokens (e.g. "Routine night shift", "Routine", "Reader").
                looks_like_id = bool(re.search(r"[\d:_-]", val)) or (len(val_words) == 1 and val.isupper() and len(val) >= 2)
                if looks_like_id and not is_single_generic and not is_all_generic_phrase:
                    add("device_id", val, field_name)
            elif any(k in lf for k in ("plate", "vehicle", "reg")):
                if _valid_vehicle_reg(val):
                    add("vehicle_reg", val, field_name)
            elif any(k in lf for k in ("location", "tower", "cell", "address", "place", "site")):
                if not is_single_generic and not is_all_generic_phrase:
                    add("location", val, field_name, {"origin": "direct_source", "extraction_method": "structured_hint", "excerpt": val[:200]})
            elif any(k in lf for k in ("org", "company", "employer", "agency", "department", "institution", "vendor")):
                if len(val) >= 2 and not val.isdigit() and not is_single_generic and not is_all_generic_phrase:
                    add("organization", val, field_name, {"origin": "direct_source", "extraction_method": "structured_hint", "excerpt": val[:200]})
            elif any(k in lf for k in ("account", "badge", "acct", "user", "uid", "login")):
                if not any(re.search(rf"(?:^|[_-]){sk}(?:$|[_-])", lf) for sk in ("status", "type", "state", "mode")) and not is_single_generic and not is_all_generic_phrase:
                    add("account_id", val, field_name)
            elif any(k in lf for k in ("email", "mail")) and EMAIL_RE.search(val):
                add("email", EMAIL_RE.search(val).group(0), field_name)  # type: ignore[union-attr]
            elif any(k in lf for k in ("ip", "host", "serverip", "client_ip", "src_ip", "dst_ip")):
                if IPV4_RE.search(val):
                    cand_ip = IPV4_RE.search(val).group(0)  # type: ignore[union-attr]
                    if _valid_ipv4(cand_ip):
                        add("ip", cand_ip, field_name)
                elif IPV6_RE.search(val):
                    cand_ip6 = IPV6_RE.search(val).group(0)  # type: ignore[union-attr]
                    if _valid_ipv6(cand_ip6):
                        add("ip", cand_ip6, field_name)

    sample = text[:max_chars] if text else ""
    if not sample:
        return list(results.values())

    for m in EMAIL_RE.finditer(sample):
        add("email", m.group(0), "regex_email", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in URL_RE.finditer(sample):
        add("url", m.group(0).rstrip(".,;:)]"), "regex_url", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in IPV4_RE.finditer(sample):
        ip = m.group(0)
        prefix = sample[max(0, m.start() - 10):m.start()].lower()
        if re.search(r"(?:ver(?:sion)?\.?\s+|\bv)$", prefix):
            continue
        if _valid_ipv4(ip):
            add("ip", ip, "regex_ipv4", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in IPV6_RE.finditer(sample):
        ip6 = m.group(0)
        if _valid_ipv6(ip6):
            add("ip", ip6, "regex_ipv6", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in MAC_RE.finditer(sample):
        add("device_id", m.group(0), "regex_mac", {"subtype": "MAC", "excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in UUID_RE.finditer(sample):
        add("device_id", m.group(0), "regex_uuid", {"subtype": "UUID", "excerpt": _make_excerpt(sample, m.start(), m.end())})
    device_digit_ids: set[str] = {
        re.sub(r"\D", "", r.normalized_value)
        for r in results.values()
        if r.entity_type == "device_id" and len(re.sub(r"\D", "", r.normalized_value)) >= 10
    }
    for m in IMEI_RE.finditer(sample):
        dev_val = m.group(1)
        if not any(ch.isdigit() for ch in dev_val):
            continue
        add("device_id", dev_val, "regex_device_tag", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
        d_only = re.sub(r"\D", "", dev_val)
        if len(d_only) >= 10:
            device_digit_ids.add(d_only)
    for m in ACCOUNT_RE.finditer(sample):
        acct_val = m.group(1)
        if not (any(ch.isdigit() for ch in acct_val) or "_" in acct_val):
            continue
        add("account_id", m.group(0).strip(), "regex_account", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in VEHICLE_IN_RE.finditer(sample):
        plate = m.group(0)
        if _valid_vehicle_reg(plate):
            add("vehicle_reg", plate, "regex_vehicle", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in VEHICLE_TAG_RE.finditer(sample):
        cand_plate = m.group(1).strip()
        if _valid_vehicle_reg(cand_plate):
            add("vehicle_reg", cand_plate, "regex_vehicle_tag", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in PHONE_RE.finditer(sample):
        cand = m.group(0).strip()
        cand_digits = re.sub(r"\D", "", cand)
        if cand_digits in device_digit_ids:
            continue
        if _valid_phone(cand):
            add("phone", cand, "regex_phone", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in HANDLE_RE.finditer(sample):
        handle = m.group(1)
        if "." not in handle or not handle.endswith(("com", "org", "net")):
            add("username", f"@{handle}", "regex_handle", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in COORD_RE.finditer(sample):
        lat, lon = float(m.group(1)), float(m.group(2))
        if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
            add("location", f"{lat:.5f}, {lon:.5f}", "regex_gps", {"lat": lat, "lon": lon, "excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in ADDRESS_LOC_RE.finditer(sample):
        loc_cand = _clean_leading_words(m.group(1), LOC_LEADING_SKIP)
        if len(loc_cand) >= 5 and loc_cand.split()[0] not in {"The", "This", "That", "Routine", "Normal", "Synthetic"}:
            add("location", loc_cand, "regex_location", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in ORG_SUFFIX_RE.finditer(sample):
        org_cand = _clean_leading_words(m.group(1), ORG_LEADING_SKIP)
        if _valid_org_candidate(org_cand):
            add("organization", org_cand, "regex_org_suffix", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in TITLE_PERSON_RE.finditer(sample):
        cand = m.group(1).strip()
        if all(p not in STOP_PERSON_WORDS for p in cand.split()):
            add("person", cand, "regex_context_person", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in INITIAL_SURNAME_RE.finditer(sample):
        cand = m.group(1).strip()
        if cand.split()[-1] not in STOP_PERSON_WORDS:
            add("person", cand, "regex_initial_surname", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in CONTEXT_PERSON_RE.finditer(sample):
        cand = m.group(1).strip()
        if all(p not in STOP_PERSON_WORDS for p in cand.split()):
            add("person", cand, "regex_named_person", {"excerpt": _make_excerpt(sample, m.start(), m.end())})
    for m in POSSESSIVE_PERSON_RE.finditer(sample):
        cand = m.group(1).strip()
        if _is_valid_transcript_person(cand):
            add(
                "person",
                cand,
                "regex_possessive_person",
                {"requires_human_verification": True, "excerpt": _make_excerpt(sample, m.start(), m.end())},
            )

    return list(results.values())


def _is_valid_transcript_person(cand: str) -> bool:
    parts = cand.strip().split()
    if len(parts) != 2:
        return False
    return all(
        len(p) >= 2 and p[0].isupper() and p[1:].islower() and p not in NON_PERSON_TRANSCRIPT_WORDS
        for p in parts
    )


def extract_transcript_entities(
    text: str,
    *,
    structured_hints: dict[str, str] | None = None,
    source_location: str = "",
    extraction_method: str = "faster_whisper_local",
    max_chars: int = 120_000,
) -> list[ExtractedEntityRef]:
    """Conservative entity extractor specifically for machine-generated speech transcripts.

    Preserves existing extract_entities_from_text() behavior for structured evidence while
    additionally detecting sentence-initial and coordinated person names when followed by
    recognized action verbs, filtering out ordinary capitalized phrases and tagging provenance.
    """
    base_entities = extract_entities_from_text(text, structured_hints=structured_hints, max_chars=max_chars)
    results: dict[tuple[str, str], ExtractedEntityRef] = {}
    for ent in base_entities:
        if ent.entity_type == "person" and ent.source_field in {"regex_context_person", "regex_named_person"}:
            if any(part in NON_PERSON_TRANSCRIPT_WORDS for part in ent.display_label.split()):
                continue
        meta = dict(ent.metadata or {})
        meta["origin"] = "machine_transcript"
        meta["extraction_method"] = extraction_method
        meta["requires_human_verification"] = True
        if source_location:
            meta.setdefault("source_location", source_location)
        results[(ent.entity_type, ent.normalized_value)] = ExtractedEntityRef(
            ent.entity_type, ent.value, ent.normalized_value, ent.display_label, ent.source_field, meta
        )

    sample = text[:max_chars] if text else ""
    if sample:
        for pat, sf in (
            (TRANSCRIPT_SUBJECT_PERSON_RE, "transcript_subject_person"),
            (TRANSCRIPT_LIST_SECOND_PERSON_RE, "transcript_coordinated_person"),
            (TRANSCRIPT_AND_PERSON_RE, "transcript_coordinated_person"),
        ):
            for m in pat.finditer(sample):
                cand = m.group(1).strip()
                if _is_valid_transcript_person(cand):
                    norm = normalize_entity_value("person", cand)
                    key = ("person", norm)
                    if key not in results:
                        meta = {
                            "origin": "machine_transcript",
                            "extraction_method": extraction_method,
                            "requires_human_verification": True,
                            "original_value": cand,
                            "excerpt": _make_excerpt(sample, m.start(), m.end()),
                        }
                        if source_location:
                            meta["source_location"] = source_location
                        results[key] = ExtractedEntityRef("person", cand, norm, cand, sf, meta)

    return list(results.values())


def propose_entity_resolutions(entities: list[dict]) -> list[dict]:
    proposals: list[dict] = []
    seen_pairs: set[tuple[str, str]] = set()
    by_type: dict[str, list[dict]] = {}
    for ent in entities:
        by_type.setdefault(ent["entity_type"], []).append(ent)

    phones = by_type.get("phone", [])
    for i in range(len(phones)):
        for j in range(i + 1, len(phones)):
            a, b = phones[i], phones[j]
            da, db = re.sub(r"\D", "", a["value"]), re.sub(r"\D", "", b["value"])
            if len(da) >= 10 and len(db) >= 10 and da[-10:] == db[-10:] and a["normalized_value"] != b["normalized_value"]:
                pair = tuple(sorted((a["entity_id"], b["entity_id"])))
                if pair not in seen_pairs:
                    seen_pairs.add(pair)
                    proposals.append(
                        {
                            "entity_a_id": a["entity_id"],
                            "entity_b_id": b["entity_id"],
                            "entity_a_label": a["display_label"],
                            "entity_b_label": b["display_label"],
                            "entity_type": "phone",
                            "similarity_score": 0.95,
                            "reason": "Same last 10 digits with different prefix/formatting; verify whether same number. Shared phone numbers do not prove common ownership.",
                        }
                    )

    people = by_type.get("person", [])
    for i in range(len(people)):
        for j in range(i + 1, len(people)):
            a, b = people[i], people[j]
            la, lb = a["normalized_value"], b["normalized_value"]
            if la == lb:
                continue
            pair = tuple(sorted((a["entity_id"], b["entity_id"])))
            if pair in seen_pairs:
                continue
            pa, pb = la.replace(".", "").split(), lb.replace(".", "").split()
            initial_match = (
                len(pa) == 2
                and len(pb) == 2
                and pa[1] == pb[1]
                and ((len(pa[0]) == 1 and pb[0].startswith(pa[0])) or (len(pb[0]) == 1 and pa[0].startswith(pb[0])))
            )
            ratio = SequenceMatcher(None, la, lb).ratio()
            if initial_match or ratio >= 0.82:
                seen_pairs.add(pair)
                proposals.append(
                    {
                        "entity_a_id": a["entity_id"],
                        "entity_b_id": b["entity_id"],
                        "entity_a_label": a["display_label"],
                        "entity_b_label": b["display_label"],
                        "entity_type": "person",
                        "similarity_score": round(0.88 if initial_match else ratio, 2),
                        "reason": (
                            "Initial + surname match; confirm whether these refer to the same person."
                            if initial_match
                            else f"Similar names ({ratio:.0%}); similar names do not prove same person — human verification needed before linking."
                        ),
                    }
                )

    locations = by_type.get("location", [])
    for i in range(len(locations)):
        for j in range(i + 1, len(locations)):
            a, b = locations[i], locations[j]
            la, lb = a["normalized_value"], b["normalized_value"]
            if la == lb or re.match(r"^-?\d+\.\d+\s*,", la) or re.match(r"^-?\d+\.\d+\s*,", lb):
                continue
            pair = tuple(sorted((a["entity_id"], b["entity_id"])))
            if pair in seen_pairs:
                continue
            ta, tb = set(re.findall(r"[a-z0-9]+", la)), set(re.findall(r"[a-z0-9]+", lb))
            ratio = SequenceMatcher(None, la, lb).ratio()
            subset_hit = len(ta) >= 2 and len(tb) >= 2 and (ta.issubset(tb) or tb.issubset(ta))
            if ratio >= 0.78 or subset_hit:
                seen_pairs.add(pair)
                proposals.append(
                    {
                        "entity_a_id": a["entity_id"],
                        "entity_b_id": b["entity_id"],
                        "entity_a_label": a["display_label"],
                        "entity_b_label": b["display_label"],
                        "entity_type": "location",
                        "similarity_score": round(max(ratio, 0.80 if subset_hit else ratio), 2),
                        "reason": "Similar location labels; do not assume same physical site without investigator verification.",
                    }
                )

    orgs = by_type.get("organization", [])
    for i in range(len(orgs)):
        for j in range(i + 1, len(orgs)):
            a, b = orgs[i], orgs[j]
            la, lb = a["normalized_value"], b["normalized_value"]
            if la == lb:
                continue
            pair = tuple(sorted((a["entity_id"], b["entity_id"])))
            if pair in seen_pairs:
                continue
            ratio = SequenceMatcher(None, la, lb).ratio()
            ta_o, tb_o = la.split(), lb.split()
            shared_lead = bool(ta_o and tb_o and len(ta_o[0]) >= 5 and ta_o[0] == tb_o[0])
            if ratio >= 0.80 or (shared_lead and ratio >= 0.75):
                seen_pairs.add(pair)
                proposals.append(
                    {
                        "entity_a_id": a["entity_id"],
                        "entity_b_id": b["entity_id"],
                        "entity_a_label": a["display_label"],
                        "entity_b_label": b["display_label"],
                        "entity_type": "organization",
                        "similarity_score": round(ratio, 2),
                        "reason": f"Similar organization names ({ratio:.0%}); human verification needed before treating as same entity.",
                    }
                )
    return proposals
