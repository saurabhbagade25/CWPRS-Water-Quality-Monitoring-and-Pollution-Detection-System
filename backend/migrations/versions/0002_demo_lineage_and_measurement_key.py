"""Track synthetic inference and enforce one measurement per sensor/reading."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0002_demo_lineage_measurement_key"
down_revision = "0001_backend_foundation"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    for table in ("model_predictions", "camera_analyses"):
        columns = {column["name"] for column in inspector.get_columns(table)}
        if "is_demo" not in columns:
            op.add_column(table, sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()))

    # Older development snapshots may have duplicate normalized rows. Keep the
    # earliest row for each key before adding the data-integrity constraint.
    if bind.dialect.name == "mysql":
        # MySQL disallows deleting from a table while directly selecting from it.
        bind.execute(text("""
            DELETE FROM sensor_measurements
            WHERE id NOT IN (
                SELECT keep_id FROM (
                    SELECT MIN(id) AS keep_id
                    FROM sensor_measurements
                    GROUP BY reading_id, sensor_key
                ) AS deduplicated_measurements
            )
        """))
    else:
        bind.execute(text("""
            DELETE FROM sensor_measurements
            WHERE id NOT IN (
                SELECT MIN(id) FROM sensor_measurements GROUP BY reading_id, sensor_key
            )
        """))
    unique_sets = {
        frozenset(constraint.get("column_names") or [])
        for constraint in inspect(bind).get_unique_constraints("sensor_measurements")
    }
    key_columns = frozenset(("reading_id", "sensor_key"))
    if key_columns not in unique_sets:
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table("sensor_measurements") as batch:
                batch.create_unique_constraint("uq_sensor_measurement_reading_key", ["reading_id", "sensor_key"])
        else:
            op.create_unique_constraint("uq_sensor_measurement_reading_key", "sensor_measurements", ["reading_id", "sensor_key"])


def downgrade():
    # Preserve lineage columns and the integrity constraint on downgrade.
    pass
