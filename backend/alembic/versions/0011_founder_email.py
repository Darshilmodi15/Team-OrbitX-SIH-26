"""Add founder_email_sent_at, email_opted_out, and email_opt_out_reason columns on users."""
from alembic import op
import sqlalchemy as sa

revision = "0011_founder_email"
down_revision = "0010_user_feedback"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("founder_email_sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "email_opted_out",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "users",
        sa.Column("email_opt_out_reason", sa.String(64), nullable=True),
    )
    op.create_index("ix_users_founder_email_sent_at", "users", ["founder_email_sent_at"])
    op.create_index("ix_users_email_opted_out", "users", ["email_opted_out"])


def downgrade():
    op.drop_index("ix_users_email_opted_out", table_name="users")
    op.drop_index("ix_users_founder_email_sent_at", table_name="users")
    op.drop_column("users", "email_opt_out_reason")
    op.drop_column("users", "email_opted_out")
    op.drop_column("users", "founder_email_sent_at")
