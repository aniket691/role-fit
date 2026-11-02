"""add apply sessions and profile application defaults

Revision ID: 002_apply_sessions
Revises: 001_initial
Create Date: 2026-09-14
"""

from alembic import op
import sqlalchemy as sa

revision = "002_apply_sessions"
down_revision = "001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "profiles",
        sa.Column("application_defaults", sa.JSON(), nullable=False, server_default=sa.text("(JSON_OBJECT())")),
    )
    op.create_table(
        "apply_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("application_id", sa.String(36), sa.ForeignKey("applications.id"), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("proposed_answers", sa.JSON(), nullable=False),
        sa.Column("confirmed_answers", sa.JSON(), nullable=False),
        sa.Column("fields_needing_confirmation", sa.JSON(), nullable=False),
        sa.Column("fill_token_hash", sa.String(128), nullable=False),
        sa.Column("fill_token_used", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("fill_report", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_apply_sessions_user_id", "apply_sessions", ["user_id"])
    op.create_index("ix_apply_sessions_job_id", "apply_sessions", ["job_id"])
    op.create_index("ix_apply_sessions_status", "apply_sessions", ["status"])


def downgrade() -> None:
    op.drop_index("ix_apply_sessions_status", table_name="apply_sessions")
    op.drop_index("ix_apply_sessions_job_id", table_name="apply_sessions")
    op.drop_index("ix_apply_sessions_user_id", table_name="apply_sessions")
    op.drop_table("apply_sessions")
    op.drop_column("profiles", "application_defaults")
