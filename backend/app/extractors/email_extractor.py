"""Email extractors (EML, MBOX, MSG) for CASEWEAVE v2."""

from __future__ import annotations

import email
import mailbox
from email.header import decode_header
from email.policy import default as default_email_policy
from pathlib import Path

from ..config import RuntimeSettings
from ..core.file_identifier import FileIdentificationResult
from .base import BaseExtractor, DirectLinkRecord, ExtractedEventRecord, ExtractionResult
from .text_structured import _make_event, _merge_entities


def _decode_mime_header(val: str | None) -> str:
    if not val:
        return ""
    parts = []
    for chunk, charset in decode_header(val):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def _extract_email_message_record(
    msg: email.message.Message, *, source_loc: str, method: str
) -> tuple[ExtractedEventRecord, str, list[str]]:
    sender = _decode_mime_header(msg.get("From"))
    to_hdr = _decode_mime_header(msg.get("To"))
    cc_hdr = _decode_mime_header(msg.get("Cc"))
    subject = _decode_mime_header(msg.get("Subject"))
    date_hdr = _decode_mime_header(msg.get("Date"))
    received_hdrs = msg.get_all("Received", []) or []

    attachments: list[str] = []
    body_parts: list[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            cdisp = str(part.get_content_disposition() or "")
            fname = part.get_filename()
            if fname or "attachment" in cdisp.lower():
                attachments.append(_decode_mime_header(fname or "attachment"))
                continue
            if part.get_content_type() == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    body_parts.append(payload.decode(part.get_content_charset() or "utf-8", errors="replace"))
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            body_parts.append(payload.decode(msg.get_content_charset() or "utf-8", errors="replace"))

    body = "\n".join(body_parts).strip()
    relay_text = "\n".join(str(r) for r in received_hdrs[:5])
    desc = f"Email '{subject or '(No Subject)'}' from {sender or 'Unknown'} to {to_hdr or 'Unknown'}"
    if body:
        desc += f" — {body[:220]}"

    links: list[DirectLinkRecord] = []
    if sender and to_hdr:
        for recipient in [r.strip() for r in to_hdr.split(",") if r.strip()][:5]:
            links.append(
                DirectLinkRecord(
                    "email" if "@" in sender else "person",
                    sender,
                    "EMAILED",
                    "email" if "@" in recipient else "person",
                    recipient,
                    f"Subject: {subject[:80]} ({source_loc})",
                )
            )

    ev = _make_event(
        date_hdr,
        event_type="email_message",
        description=desc,
        source_location=source_loc,
        extraction_method=method,
        structured_hints={"from": sender, "to": f"{to_hdr}, {cc_hdr}".strip(", ")},
        confidence=0.92,
        direct_links=links,
    )
    full_blob = f"From: {sender}\nTo: {to_hdr}\nCc: {cc_hdr}\nSubject: {subject}\nDate: {date_hdr}\nReceived:\n{relay_text}\n\n{body}"
    return ev, full_blob, attachments


class EmailExtractor(BaseExtractor):
    name = "EmailExtractor"
    supported_formats = {"eml", "mbox", "msg"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        fmt = ident.detected_format
        if fmt == "eml":
            try:
                msg = email.message_from_bytes(working_path.read_bytes(), policy=default_email_policy)
                ev, text_blob, attachments = _extract_email_message_record(msg, source_loc="eml:message", method="stdlib_email_parser")
                entities = _merge_entities([ev], text_blob)
                return ExtractionResult(
                    file_identification=ident,
                    status="Successfully analysed",
                    extraction_method="stdlib_email_parser",
                    extracted_text=text_blob[:80_000],
                    events=[ev],
                    entities=entities,
                    metadata={"subject": _decode_mime_header(msg.get("Subject")), "from": _decode_mime_header(msg.get("From")), "to": _decode_mime_header(msg.get("To")), "attachments": attachments},
                    confidence=0.93,
                    summary=f"Parsed EML email ({len(attachments)} attachment(s)).",
                    plain_summary=f"Email '{_decode_mime_header(msg.get('Subject')) or '(No Subject)'}': extracted sender, recipients, body, and {len(entities)} identifiers.",
                )
            except Exception as exc:
                return ExtractionResult(file_identification=ident, status="Corrupted", extraction_method="stdlib_email_parser", errors=[f"Malformed EML: {exc}"], summary="Corrupted EML.", plain_summary="Corrupted email (.eml) file.")

        if fmt == "mbox":
            events, blobs, all_atts = [], [], []
            mbox_obj = None
            try:
                mbox_obj = mailbox.mbox(str(working_path), create=False)
                for idx, msg in enumerate(mbox_obj, start=1):
                    if idx > 500:
                        break
                    ev, blob, atts = _extract_email_message_record(msg, source_loc=f"mbox message #{idx}", method="stdlib_mbox_parser")
                    events.append(ev)
                    blobs.append(blob)
                    all_atts.extend(atts)
            except Exception as exc:
                return ExtractionResult(file_identification=ident, status="Corrupted", extraction_method="stdlib_mbox_parser", errors=[f"Malformed MBOX: {exc}"], summary="Corrupted MBOX.", plain_summary="Corrupted MBOX mailbox file.")
            finally:
                if mbox_obj is not None:
                    mbox_obj.close()
            joined = "\n\n---\n\n".join(blobs)[:100_000]
            entities = _merge_entities(events, joined)
            return ExtractionResult(
                file_identification=ident,
                status="Successfully analysed",
                extraction_method="stdlib_mbox_parser",
                extracted_text=joined,
                events=events,
                entities=entities,
                metadata={"message_count": len(events), "attachments": all_atts[:100]},
                confidence=0.9,
                summary=f"Extracted {len(events)} emails from MBOX.",
                plain_summary=f"Mailbox archive: extracted {len(events)} emails and {len(entities)} identifiers.",
            )

        msg_obj = None
        try:
            import extract_msg
        except ImportError:
            msg_err = (
                "Optional dependency 'extract-msg' is not installed in this Python environment; "
                "Outlook .msg parsing is unavailable (excluded because its transitive dependencies "
                "lack binary wheels on PyPI)."
            )
            return ExtractionResult(
                file_identification=ident,
                status="Processing failed",
                extraction_method="extract_msg_parser",
                errors=[msg_err],
                limitations=["EML and MBOX parsing remain available via the Python standard library."],
                summary="Outlook MSG parser unavailable (extract-msg not installed).",
                plain_summary=msg_err,
            )
        try:
            msg_obj = extract_msg.Message(str(working_path))
            sender, to_hdr, cc_hdr, subject, date_str, body = (
                str(msg_obj.sender or ""),
                str(msg_obj.to or ""),
                str(msg_obj.cc or ""),
                str(msg_obj.subject or ""),
                str(msg_obj.date or ""),
                str(msg_obj.body or ""),
            )
            atts = [str(getattr(a, "longFilename", None) or getattr(a, "shortFilename", None) or "attachment") for a in (msg_obj.attachments or [])]
            links = [DirectLinkRecord("email" if "@" in sender else "person", sender, "EMAILED", "email" if "@" in to_hdr else "person", to_hdr, f"MSG '{subject[:60]}'")] if sender and to_hdr else []
            ev = _make_event(date_str, event_type="email_message", description=f"Outlook MSG '{subject or '(No Subject)'}' from {sender} to {to_hdr} — {body[:200]}", source_location="msg:body", extraction_method="extract_msg_parser", structured_hints={"from": sender, "to": f"{to_hdr}, {cc_hdr}".strip(", ")}, confidence=0.9, direct_links=links)
            blob = f"From: {sender}\nTo: {to_hdr}\nSubject: {subject}\nDate: {date_str}\n\n{body}"
            entities = _merge_entities([ev], blob)
            return ExtractionResult(
                file_identification=ident,
                status="Successfully analysed",
                extraction_method="extract_msg_parser",
                extracted_text=blob[:80_000],
                events=[ev],
                entities=entities,
                metadata={"subject": subject, "from": sender, "to": to_hdr, "attachments": atts},
                confidence=0.9,
                summary=f"Extracted Outlook MSG ({len(atts)} attachment(s)).",
                plain_summary=f"Outlook email '{subject or '(No Subject)'}': read body, headers, and {len(entities)} identifiers.",
            )
        except Exception as exc:
            status = "Encrypted" if any(k in str(exc).lower() for k in ("encrypt", "password")) else "Corrupted"
            return ExtractionResult(file_identification=ident, status=status, extraction_method="extract_msg_parser", errors=[f"Unable to open Outlook MSG: {exc}"], summary=f"{status} Outlook MSG.", plain_summary=f"{status} Outlook email (.msg).")
        finally:
            if msg_obj is not None:
                try:
                    msg_obj.close()
                except Exception:
                    pass
