"""Add email_outbox, chat_misuse_logs, user_notification_reads, preference flags, and login context."""
from alembic import op
import sqlalchemy as sa

revision = "0012_notifications_outbox"
down_revision = "0011_founder_email"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "email_outbox",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("idempotency_key", sa.String(160), unique=True, nullable=True, index=True),
        sa.Column("category", sa.String(24), nullable=False, index=True),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("to_address", sa.String(255), nullable=False, index=True),
        sa.Column("from_address", sa.String(255), nullable=False),
        sa.Column("reply_to", sa.String(255), nullable=True),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("text_body", sa.Text(), nullable=False),
        sa.Column("html_body", sa.Text(), nullable=True),
        sa.Column("language", sa.String(16), nullable=False, server_default="en"),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending", index=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("provider", sa.String(32), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_email_outbox_pending_poll",
        "email_outbox",
        ["status", "next_attempt_at", "priority"],
    )

    op.add_column(
        "notification_preferences",
        sa.Column(
            "product_emails_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    op.add_column(
        "notification_preferences",
        sa.Column(
            "browser_chat_notifications_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )

    op.add_column("device_sessions", sa.Column("browser_name", sa.String(64), nullable=True))
    op.add_column("device_sessions", sa.Column("os_name", sa.String(64), nullable=True))
    op.add_column("device_sessions", sa.Column("approx_location", sa.String(160), nullable=True))

    op.create_table(
        "chat_misuse_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("conversation_id", sa.String(36), nullable=True, index=True),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("reason", sa.String(64), nullable=False),
        sa.Column(
            "warning_email_sent",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )

    op.create_table(
        "user_notification_reads",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "notification_id",
            sa.String(36),
            sa.ForeignKey("notifications.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "uq_user_notification_reads_pair",
        "user_notification_reads",
        ["user_id", "notification_id"],
        unique=True,
    )


def downgrade():
    op.drop_index("uq_user_notification_reads_pair", table_name="user_notification_reads")
    op.drop_table("user_notification_reads")
    op.drop_table("chat_misuse_logs")
    op.drop_column("device_sessions", "approx_location")
    op.drop_column("device_sessions", "os_name")
    op.drop_column("device_sessions", "browser_name")
    op.drop_column("notification_preferences", "browser_chat_notifications_enabled")
    op.drop_column("notification_preferences", "product_emails_enabled")
    op.drop_index("ix_email_outbox_pending_poll", table_name="email_outbox")
    op.drop_table("email_outbox")
