"""Add immutable trained-model versions and per-device active model pointers."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "0008_versioned_ml_models"
down_revision = "0007_admin_email_grants"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("ml_model_versions"):
        op.create_table(
            "ml_model_versions",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("device_id", sa.String(100), nullable=False),
            sa.Column("version", sa.String(120), nullable=False),
            sa.Column("artifact_path", sa.String(512), nullable=False),
            sa.Column("artifact_sha256", sa.String(64), nullable=False),
            sa.Column("dataset_path", sa.String(512), nullable=False),
            sa.Column("dataset_sha256", sa.String(64), nullable=False),
            sa.Column("feature_order", sa.JSON(), nullable=False),
            sa.Column("labels", sa.JSON(), nullable=False),
            sa.Column("metrics", sa.JSON(), nullable=False),
            sa.Column("class_counts", sa.JSON(), nullable=False),
            sa.Column("sensor_config", sa.JSON(), nullable=False),
            sa.Column("training_samples", sa.Integer(), nullable=False),
            sa.Column(
                "trained_by_user_id",
                sa.Integer().with_variant(mysql.INTEGER(unsigned=True), "mysql"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["trained_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.UniqueConstraint("device_id", "version", name="uq_ml_model_version_device_version"),
        )
        op.create_index("ix_ml_model_versions_device_created", "ml_model_versions", ["device_id", "created_at"])

    if not inspector.has_table("device_ml_state"):
        op.create_table(
            "device_ml_state",
            sa.Column("device_id", sa.String(100), primary_key=True),
            sa.Column("active_model_version_id", sa.Integer(), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["active_model_version_id"], ["ml_model_versions.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_device_ml_state_active_model_version_id", "device_ml_state", ["active_model_version_id"])


def downgrade():
    op.drop_table("device_ml_state")
    op.drop_table("ml_model_versions")
