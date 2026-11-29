"""Add live_location_tracks table with expiry and precise SOS telemetry columns."""
from alembic import op
import sqlalchemy as sa

revision = "0009_live_location_and_sos_precision"
down_revision = "0008_email_otp_verification"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "live_location_tracks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("session_id", sa.String(36), nullable=False, index=True),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("accuracy_m", sa.Float(), nullable=True),
        sa.Column("speed_mps", sa.Float(), nullable=True),
        sa.Column("heading_deg", sa.Float(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true(), index=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )
    op.create_index(
        "ix_live_location_tracks_user_active",
        "live_location_tracks",
        ["user_id", "is_active", "expires_at"],
    )

    op.add_column("sos_requests", sa.Column("accuracy_m", sa.Float(), nullable=True))
    op.add_column("sos_requests", sa.Column("reporter_name", sa.String(255), nullable=True))
    op.add_column(
        "sos_requests",
        sa.Column("location_timestamp", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "sos_requests",
        sa.Column(
            "contact_phone_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade():
    op.drop_column("sos_requests", "contact_phone_verified")
    op.drop_column("sos_requests", "location_timestamp")
    op.drop_column("sos_requests", "reporter_name")
    op.drop_column("sos_requests", "accuracy_m")
    op.drop_index("ix_live_location_tracks_user_active", table_name="live_location_tracks")
    op.drop_table("live_location_tracks")
