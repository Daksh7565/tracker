"""The first tables: users, cameras, sessions, persons, face_embeddings, activity_segments.

Revision ID: 0001
Revises:
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_table(
        "cameras",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("source_type", sa.String(10), nullable=False),
        sa.Column("source_uri", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.CheckConstraint("source_type IN ('file', 'rtsp')", name="ck_cameras_source_type"),
        sa.PrimaryKeyConstraint("id", name="pk_cameras"),
    )
    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("camera_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("started_at", TS, nullable=False),
        sa.Column("ended_at", TS, nullable=True),
        sa.Column("end_reason", sa.String(20), nullable=True),
        sa.Column("last_heartbeat_at", TS, nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.CheckConstraint("status IN ('starting', 'running', 'ended')", name="ck_sessions_status"),
        sa.CheckConstraint(
            "end_reason IS NULL OR end_reason IN ('stopped', 'switched', 'video_ended', 'worker_lost', 'error')",
            name="ck_sessions_end_reason",
        ),
        sa.ForeignKeyConstraint(["camera_id"], ["cameras.id"], name="fk_sessions_camera_id_cameras"),
        sa.PrimaryKeyConstraint("id", name="pk_sessions"),
    )
    op.create_index("ix_sessions_camera_id", "sessions", ["camera_id"])
    op.create_table(
        "persons",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(50), nullable=False),
        sa.Column("thumbnail", sa.LargeBinary(), nullable=True),
        sa.Column("first_seen_at", TS, nullable=False),
        sa.Column("last_seen_at", TS, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_persons"),
    )
    op.create_table(
        "face_embeddings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column("vector", sa.LargeBinary(), nullable=False),
        sa.Column("quality", sa.Float(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(["person_id"], ["persons.id"], name="fk_face_embeddings_person_id_persons",
                                ondelete="CASCADE"),  # fmt: skip
        sa.PrimaryKeyConstraint("id", name="pk_face_embeddings"),
    )
    op.create_index("ix_face_embeddings_person_id", "face_embeddings", ["person_id"])
    op.create_table(
        "activity_segments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=True),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("camera_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("started_at", TS, nullable=False),
        sa.Column("ended_at", TS, nullable=True),
        sa.CheckConstraint("state IN ('working', 'phone', 'idle', 'away')", name="ck_activity_segments_state"),
        sa.CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="ck_activity_segments_ends_after_start"),
        sa.ForeignKeyConstraint(["person_id"], ["persons.id"], name="fk_activity_segments_person_id_persons",
                                ondelete="SET NULL"),  # fmt: skip
        sa.ForeignKeyConstraint(["session_id"], ["sessions.id"], name="fk_activity_segments_session_id_sessions",
                                ondelete="CASCADE"),  # fmt: skip
        sa.ForeignKeyConstraint(["camera_id"], ["cameras.id"], name="fk_activity_segments_camera_id_cameras"),
        sa.PrimaryKeyConstraint("id", name="pk_activity_segments"),
    )
    op.create_index("ix_activity_segments_session_id", "activity_segments", ["session_id"])
    op.create_index("ix_activity_segments_camera_id", "activity_segments", ["camera_id"])
    op.create_index("ix_activity_segments_started_at", "activity_segments", ["started_at"])
    op.create_index("ix_activity_segments_person_started", "activity_segments", ["person_id", "started_at"])


def downgrade() -> None:
    op.drop_table("activity_segments")
    op.drop_table("face_embeddings")
    op.drop_table("persons")
    op.drop_table("sessions")
    op.drop_table("cameras")
    op.drop_table("users")
