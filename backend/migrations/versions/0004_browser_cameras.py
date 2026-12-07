"""Browser cameras (source type 'browser'): a phone's camera, sent by the dashboard in its browser.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

CK = "ck_cameras_source_type"
NAME = "uq_cameras_active_name"  # 0003's index


def _source_types(allowed: str) -> None:
    # Every check on source_type goes, by its real name, and one new check takes their place.
    old = [ck["name"] for ck in sa.inspect(op.get_bind()).get_check_constraints("cameras")
           if ck.get("name") and "source_type" in (ck.get("sqltext") or "")]  # fmt: skip
    if op.get_bind().dialect.name == "sqlite":
        # (the tests) SQLite changes a table by rebuilding it. The rebuild keeps the old checks unless they
        # are dropped here (0002 left 0001's in place on SQLite), and loses 0003's expression index, which is
        # made again.
        op.drop_index(op.f(NAME), table_name="cameras")
        with op.batch_alter_table("cameras", recreate="always") as b:
            for name in old:
                b.drop_constraint(op.f(name), type_="check")
            b.create_check_constraint(op.f(CK), f"source_type IN ({allowed})")
        op.create_index(op.f(NAME), "cameras", [sa.text("lower(name)")], unique=True,
                        sqlite_where=sa.text("is_active"))  # fmt: skip
    else:
        for name in old:
            op.drop_constraint(op.f(name), "cameras", type_="check")
        op.create_check_constraint(op.f(CK), "cameras", f"source_type IN ({allowed})")


def upgrade() -> None:
    _source_types("'file', 'rtsp', 'device', 'browser'")


def downgrade() -> None:
    # Fails while a 'browser' camera exists: remove those cameras first.
    _source_types("'file', 'rtsp', 'device'")
