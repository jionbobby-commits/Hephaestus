r"""Safety tests for the empty-desktop V2 bootstrap.

These tests use temporary SQLite files only; the real
%LOCALAPPDATA%\Hephaestus\hephaestus.db is never opened.
"""
from __future__ import annotations

from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import FrontendState, Note
from app.v2.bootstrap import bootstrap_empty_v2
from app.v2.migrate import MIGRATION_CHECKSUM, MIGRATION_VERSION
from app.v2.models import SchemaMigrationV2
from app.v2.status import detect_data_mode


def _fresh_legacy_engine(tmp_path):
    engine = create_engine(
        "sqlite:///" + (tmp_path / "empty.db").as_posix(),
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    return engine


def test_empty_database_gets_v2_schema_and_marker(tmp_path):
    engine = _fresh_legacy_engine(tmp_path)
    result = bootstrap_empty_v2(engine)

    assert result["bootstrapped"] is True
    assert result["reason"] == "empty_database"
    tables = set(inspect(engine).get_table_names())
    assert "v2_notes" in tables
    assert "v2_conversations" in tables
    with Session(engine) as session:
        marker = session.get(SchemaMigrationV2, MIGRATION_VERSION)
        assert marker is not None
        assert marker.checksum == MIGRATION_CHECKSUM
        assert detect_data_mode(session)["data_mode"] == "v2_ready"

    again = bootstrap_empty_v2(engine)
    assert again["bootstrapped"] is False
    assert again["reason"] == "v2_schema_present"

    # The legacy tables remain present and untouched.
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Note)) == 0
        assert session.scalar(select(func.count()).select_from(FrontendState)) == 0


def test_database_with_legacy_note_is_never_migrated(tmp_path):
    engine = _fresh_legacy_engine(tmp_path)
    with Session(engine) as session:
        session.add(Note(title="真实笔记", content="keep me", category="生活"))
        session.commit()

    result = bootstrap_empty_v2(engine)

    assert result["bootstrapped"] is False
    assert result["reason"] == "legacy_data_present"
    assert result["legacy_notes"] == 1
    tables = set(inspect(engine).get_table_names())
    assert not any(name.startswith("v2_") for name in tables)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Note)) == 1
        assert detect_data_mode(session)["data_mode"] == "legacy"


def test_database_with_frontend_state_is_never_migrated(tmp_path):
    engine = _fresh_legacy_engine(tmp_path)
    with Session(engine) as session:
        session.add(FrontendState(id=1, payload={"notes": [], "tags": [], "ui": {}}))
        session.commit()

    result = bootstrap_empty_v2(engine)

    assert result["bootstrapped"] is False
    assert result["reason"] == "legacy_data_present"
    assert result["legacy_states"] == 1
    tables = set(inspect(engine).get_table_names())
    assert not any(name.startswith("v2_") for name in tables)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(FrontendState)) == 1
        assert detect_data_mode(session)["data_mode"] == "legacy"
