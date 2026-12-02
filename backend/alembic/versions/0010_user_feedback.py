"""Add user_feedback table for storing user ratings, messages, and support email delivery status."""
from alembic import op
import sqlalchemy as sa

revision = "0010_user_feedback"
down_revision = "0009_live_location_and_sos_precision"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "user_feedback",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("contact", sa.String(255), nullable=True),
        sa.Column("page_path", sa.String(255), nullable=True),
        sa.Column("language", sa.String(16), nullable=True),
        sa.Column(
            "email_delivery_status",
            sa.String(32),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )


def downgrade():
    op.drop_table("user_feedback")
