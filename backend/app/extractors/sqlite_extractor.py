"""Read-only SQLite, Browser History, and Mobile Messaging DB extractor for CASEWEAVE v2."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from ..config import RuntimeSettings
from ..core.file_identifier import FileIdentificationResult
from .base import BaseExtractor, ExtractedEventRecord, ExtractionResult
from .text_structured import _make_event, _merge_entities


class SQLiteExtractor(BaseExtractor):
    name = "SQLiteExtractor"
    supported_formats = {"sqlite"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        conn = None
        tables: list[str] = []
        try:
            uri = f"file:{working_path.resolve().as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=10)
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            tables = [row["name"] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
        except sqlite3.DatabaseError as exc:
            msg = str(exc).lower()
            status = "Encrypted" if any(k in msg for k in ("encrypted", "not a database")) else "Corrupted"
            return ExtractionResult(
                file_identification=ident,
                status=status,
                extraction_method="sqlite_readonly_inspector",
                errors=[f"Unable to open SQLite database: {exc}"],
                summary=f"{status} SQLite database.",
                plain_summary=f"Database appears {'encrypted/locked' if status == 'Encrypted' else 'damaged'}.",
            )

        events: list[ExtractedEventRecord] = []
        table_summaries: dict[str, int] = {}
        preview_lines: list[str] = []
        warnings: list[str] = []
        profile = "SQLite Database"
        max_rows = min(500, settings.sqlite_max_rows_per_table)

        try:
            assert conn is not None
            cur = conn.cursor()
            tset = set(tables)

            if {"urls", "visits"}.issubset(tset):
                profile = "Chromium Browser History"
                rows = cur.execute(
                    "SELECT u.url, u.title, v.visit_time FROM visits v JOIN urls u ON v.url = u.id ORDER BY v.visit_time DESC LIMIT ?",
                    (max_rows,),
                ).fetchall()
                for idx, row in enumerate(rows, start=1):
                    desc = f"Visited website: {row['title'] or '(No Title)'} -> {row['url']}"
                    preview_lines.append(desc)
                    events.append(_make_event(row["visit_time"], event_type="browser_visit", description=desc, source_location=f"sqlite:visits row #{idx}", extraction_method="sqlite_chromium_history", confidence=0.95))

            elif {"moz_places", "moz_historyvisits"}.issubset(tset):
                profile = "Firefox Places History"
                rows = cur.execute(
                    "SELECT p.url, p.title, (h.visit_date / 1000000) AS visit_sec FROM moz_historyvisits h JOIN moz_places p ON h.place_id = p.id ORDER BY h.visit_date DESC LIMIT ?",
                    (max_rows,),
                ).fetchall()
                for idx, row in enumerate(rows, start=1):
                    desc = f"Firefox visit: {row['title'] or '(No Title)'} -> {row['url']}"
                    preview_lines.append(desc)
                    events.append(_make_event(row["visit_sec"], event_type="browser_visit", description=desc, source_location=f"sqlite:moz_historyvisits row #{idx}", extraction_method="sqlite_firefox_history", confidence=0.95))

            for tbl in tables[:25]:
                try:
                    cnt = cur.execute(f'SELECT COUNT(*) AS c FROM "{tbl}"').fetchone()
                    table_summaries[tbl] = int(cnt["c"]) if cnt else 0
                except Exception as exc:
                    warnings.append(f"Table '{tbl}' count error: {exc}")
                    continue

                if profile != "SQLite Database" and tbl in {"urls", "visits", "moz_places", "moz_historyvisits"}:
                    continue

                try:
                    cols_info = cur.execute(f'PRAGMA table_info("{tbl}")').fetchall()
                    col_names = [c["name"] for c in cols_info]
                    ts_col = next((c for c in col_names if any(k in c.lower() for k in ("time", "date", "created", "sent", "stamp"))), None)
                    interesting = [c for c in col_names if any(k in c.lower() for k in ("body", "text", "msg", "message", "url", "title", "phone", "address", "sender", "from", "to", "name", "lat", "lon", "location"))]
                    cocoa = any(c.startswith("Z") for c in col_names)
                    if ts_col or interesting:
                        for r_idx, srow in enumerate(cur.execute(f'SELECT * FROM "{tbl}" LIMIT ?', (min(250, max_rows),)).fetchall(), start=1):
                            rd = {k: srow[k] for k in col_names if srow[k] is not None and not isinstance(srow[k], bytes)}
                            if not rd:
                                continue
                            desc = f"[{tbl}] " + "; ".join(f"{k}={v}" for k, v in list(rd.items())[:6])
                            preview_lines.append(desc[:300])
                            events.append(
                                _make_event(
                                    rd.get(ts_col) if ts_col else None,
                                    event_type="sqlite_record",
                                    description=desc[:400],
                                    source_location=f"sqlite:{tbl} row #{r_idx}",
                                    extraction_method="sqlite_table_inspector",
                                    structured_hints={str(k): str(v) for k, v in rd.items()},
                                    confidence=0.86,
                                    cocoa_hint=cocoa,
                                )
                            )
                except Exception as exc:
                    warnings.append(f"Partial error in table '{tbl}': {exc}")
        finally:
            if conn is not None:
                conn.close()

        full_text = f"SQLite Profile: {profile}\nTables: {table_summaries}\n\n" + "\n".join(preview_lines)
        entities = _merge_entities(events, full_text[:80_000])
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed",
            extraction_method="sqlite_readonly_inspector",
            extracted_text=full_text[:100_000],
            events=events,
            entities=entities,
            metadata={"profile": profile, "tables": table_summaries},
            warnings=warnings,
            confidence=0.92,
            summary=f"Inspected {profile} ({len(tables)} tables, {len(events)} records).",
            plain_summary=f"{profile}: read {len(events)} records across {len(tables)} table(s) and found {len(entities)} identifiers.",
        )
