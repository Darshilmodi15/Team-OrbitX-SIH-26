"""Add failed_login_events table for login failure telemetry and spike alerting (I3).

Revision ID: 0013_failed_login_logs
Revises: 0012_notifications_outbox
Create Date: 2026-12-02
"""
from alembic import op
import sqlalchemy as sa

revision = "0013_failed_login_logs"
down_revision = "0012_notifications_outbox"
branch_labels = None
depends_on = None


def _table_exists(name: str) -> bool:
    bind = op.get_bind()
    return sa.inspect(bind).has_table(name)


def upgrade() -> None:
    if not _table_exists("failed_login_events"):
        op.create_table(
            "failed_login_events",
            sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
            sa.Column("endpoint", sa.String(length=32), nullable=False),
            sa.Column("reason_code", sa.String(length=64), nullable=False),
            sa.Column("identifier_masked", sa.String(length=160), nullable=True),
            sa.Column("ip_address", sa.String(length=64), nullable=True),
            sa.Column("user_agent", sa.String(length=255), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_failed_login_events_created_at", "failed_login_events", ["created_at"])
        op.create_index("ix_failed_login_events_reason_code", "failed_login_events", ["reason_code"])
        op.create_index(
            "ix_failed_login_created_reason",
            "failed_login_events",
            ["created_at", "reason_code"],
        )


def downgrade() -> None:
    if _table_exists("failed_login_events"):
        op.drop_index("ix_failed_login_created_reason", table_name="failed_login_events")
        op.drop_index("ix_failed_login_events_reason_code", table_name="failed_login_events")
        op.drop_index("ix_failed_login_events_created_at", table_name="failed_login_events")
        op.drop_table("failed_login_events")
