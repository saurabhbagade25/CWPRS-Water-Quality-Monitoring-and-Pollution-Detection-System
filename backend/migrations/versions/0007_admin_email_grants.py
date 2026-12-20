"""Add admin-managed Google email grants and verified-email state."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "0007_admin_email_grants"
down_revision = "0006_admin_viewer_roles"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "google_email_verified" not in {column["name"] for column in inspector.get_columns("users")}:
        op.add_column(
            "users",
            sa.Column("google_email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if not inspector.has_table("admin_email_grants"):
        op.create_table(
            "admin_email_grants",
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column(
                "granted_by_user_id",
                sa.Integer().with_variant(mysql.INTEGER(unsigned=True), "mysql"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["granted_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("email"),
        )


def downgrade():
    op.drop_table("admin_email_grants")
    op.drop_column("users", "google_email_verified")
