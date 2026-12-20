"""Add composite indexes for high-volume device history lookups."""
from alembic import op
from sqlalchemy import inspect

revision = "0003_device_history_indexes"
down_revision = "0002_demo_lineage_measurement_key"
branch_labels = None
depends_on = None


INDEXES = (
    ("sensor_readings", "ix_sensor_readings_device_timestamp", ["device_id", "timestamp"]),
    ("gps_points", "ix_gps_points_device_timestamp", ["device_id", "timestamp"]),
    ("camera_images", "ix_camera_images_device_captured", ["device_id", "captured_at"]),
    ("camera_images", "ix_camera_images_captured_at", ["captured_at"]),
    ("camera_analyses", "ix_camera_analyses_image_created", ["image_id", "created_at"]),
    ("model_predictions", "ix_model_predictions_reading_created", ["reading_id", "created_at"]),
    ("waste_detection_events", "ix_waste_events_device_timestamp", ["device_id", "timestamp"]),
)


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    for table, name, columns in INDEXES:
        existing = {index["name"] for index in inspector.get_indexes(table)}
        if name not in existing:
            op.create_index(name, table, columns, unique=False)
            inspector = inspect(bind)


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    for table, name, _columns in reversed(INDEXES):
        existing = {index["name"] for index in inspector.get_indexes(table)}
        if name in existing:
            op.drop_index(name, table_name=table)
            inspector = inspect(bind)
