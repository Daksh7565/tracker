"""Two cameras in the list can't share a name (case ignored); removed cameras don't count.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

NAME = "uq_cameras_active_name"


def upgrade() -> None:
    clashes = op.get_bind().execute(sa.text(
        "SELECT min(name) FROM cameras WHERE is_active GROUP BY lower(name) HAVING count(*) > 1")).scalars().all()  # fmt: skip
    if clashes:
        raise RuntimeError(f"Rename or remove the cameras that share these names first: {', '.join(clashes)}")
    op.create_index(op.f(NAME), "cameras", [sa.text("lower(name)")], unique=True,
                    postgresql_where=sa.text("is_active"), sqlite_where=sa.text("is_active"))  # fmt: skip


def downgrade() -> None:
    op.drop_index(op.f(NAME), table_name="cameras")
