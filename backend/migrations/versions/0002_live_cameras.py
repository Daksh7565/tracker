"""Live cameras (source type 'device'), and which worker ran each session.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

CK = "ck_cameras_source_type"


def _source_types(allowed: str) -> None:
    if op.get_bind().dialect.name == "sqlite":
        # (the tests) A batch rebuild doesn't carry CHECK constraints over, so only the new one is added.
        with op.batch_alter_table("cameras", recreate="always") as b:
            b.create_check_constraint(op.f(CK), f"source_type IN ({allowed})")
    else:
        # Drop the old check by its real name: 0001 created it as ck_cameras_ck_cameras_source_type.
        for ck in sa.inspect(op.get_bind()).get_check_constraints("cameras"):
            if ck.get("name") and "source_type" in (ck.get("sqltext") or ""):
                op.drop_constraint(op.f(ck["name"]), "cameras", type_="check")
        op.create_check_constraint(op.f(CK), "cameras", f"source_type IN ({allowed})")


def upgrade() -> None:
    _source_types("'file', 'rtsp', 'device'")
    with op.batch_alter_table("sessions") as b:
        b.add_column(sa.Column("worker_id", sa.String(100), nullable=True))
        b.add_column(sa.Column("worker_device", sa.String(100), nullable=True))


def downgrade() -> None:
    # Fails while a 'device' camera exists: remove those cameras first.
    with op.batch_alter_table("sessions") as b:
        b.drop_column("worker_device")
        b.drop_column("worker_id")
    _source_types("'file', 'rtsp'")
