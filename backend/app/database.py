"""SQLite database engine and session management for CASEWEAVE v2."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import DB_PATH, ensure_directories


ensure_directories()
SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
    future=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_schema_columns() -> None:
    """Non-destructively add new columns to existing SQLite tables without touching stored rows."""
    migrations = {
        "evidence_files": [
            ("acquired_at", "DATETIME"),
            ("pre_hash_verified", "BOOLEAN DEFAULT 0"),
            ("post_hash_verified", "BOOLEAN DEFAULT 0"),
            ("last_accessed_at", "DATETIME"),
            ("access_count", "INTEGER DEFAULT 0"),
        ],
        "relationship_edges": [
            ("confidence", "FLOAT DEFAULT 0.85"),
            ("match_reason", "TEXT DEFAULT ''"),
        ],
        "evidence_selection_decisions": [
            ("initial_snapshot_json", "TEXT DEFAULT '{}'"),
        ],
        "investigator_feedback_entries": [
            ("multi_case_ids_json", "TEXT DEFAULT '[]'"),
            ("proposed_correction_text", "TEXT DEFAULT ''"),
            ("original_conclusion_snapshot_json", "TEXT DEFAULT '{}'"),
            ("validation_override_reason", "TEXT"),
            ("case_deleted", "BOOLEAN DEFAULT 0"),
            ("case_deleted_at", "DATETIME"),
            ("deleted_case_id", "VARCHAR(32)"),
        ],
        "reasoning_correction_iterations": [
            ("workflow_stage", "VARCHAR(48) DEFAULT 'examine'"),
            ("previous_conclusion_json", "TEXT DEFAULT '{}'"),
            ("revised_conclusion_json", "TEXT DEFAULT '{}'"),
        ],
        "feedback_context_sessions": [
            ("case_deleted", "BOOLEAN DEFAULT 0"),
            ("case_deleted_at", "DATETIME"),
            ("deleted_case_ids_json", "TEXT DEFAULT '[]'"),
        ],
    }
    with engine.begin() as conn:
        for table, cols in migrations.items():
            existing = {row[1] for row in conn.exec_driver_sql(f'PRAGMA table_info("{table}")').fetchall()}
            if not existing:
                continue
            for col_name, col_def in cols:
                if col_name not in existing:
                    conn.exec_driver_sql(f'ALTER TABLE "{table}" ADD COLUMN "{col_name}" {col_def}')


def init_db() -> None:
    from . import models  # noqa: F401

    ensure_directories()
    Base.metadata.create_all(bind=engine)
    _ensure_schema_columns()
