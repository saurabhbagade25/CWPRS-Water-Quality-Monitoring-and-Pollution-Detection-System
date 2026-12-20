"""Normalize account roles for the admin/viewer permission model."""
from alembic import op
import sqlalchemy as sa

revision = "0006_admin_viewer_roles"
down_revision = "0005_camera_and_final_classification"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    users = sa.table("users", sa.column("role", sa.String(20)))
    bind.execute(users.update().where(users.c.role != "ADMIN").values(role="VIEWER"))


def downgrade():
    # Admin and viewer grants cannot be mapped back to the former role model.
    pass
