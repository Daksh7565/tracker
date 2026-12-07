"""The migration builds exactly the tables the models describe, and can be undone."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app.models import Base

BACKEND = Path(__file__).resolve().parent.parent


def _config(url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["configure_logger"] = False
    return cfg


def test_upgrade_matches_models_and_downgrade_empties(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    cfg = _config(url)
    command.upgrade(cfg, "head")
    engine = create_engine(url)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": False}), Base.metadata)
    assert diff == []
    assert set(inspect(engine).get_table_names()) >= {"users", "cameras", "sessions", "persons", "face_embeddings",
                                                      "activity_segments"}  # fmt: skip
    with engine.connect() as conn:  # an expression index, which compare_metadata skips on SQLite
        sql = conn.execute(text("SELECT sql FROM sqlite_master WHERE name = 'uq_cameras_active_name'")).scalar()
    assert sql and "UNIQUE" in sql and "lower(name)" in sql and "WHERE is_active" in sql
    with engine.connect() as conn:  # one check on the source type, with every kind (compare_metadata skips checks)
        table = conn.execute(text("SELECT sql FROM sqlite_master WHERE name = 'cameras'")).scalar()
    assert table.count("source_type IN") == 1
    assert "source_type IN ('file', 'rtsp', 'device', 'browser')" in table
    command.downgrade(cfg, "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    engine.dispose()
