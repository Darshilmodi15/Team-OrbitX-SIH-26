"""Email OTP verification table and email/phone verification status columns on users."""
from alembic import op
import sqlalchemy as sa

revision = "0008_email_otp_verification"
down_revision = "0007_sih_upgrades"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("phone_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # Existing Google OAuth accounts already proved verified email ownership via Google ID tokens.
    op.execute(
        sa.text(
            "UPDATE users SET email_verified = TRUE, email_verified_at = created_at "
            "WHERE google_subject IS NOT NULL"
        )
    )
    op.create_table(
        "email_verification_otps",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("email", sa.String(255), nullable=False, index=True),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )


def downgrade():
    op.drop_table("email_verification_otps")
    op.drop_column("users", "phone_verified")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "email_verified")
