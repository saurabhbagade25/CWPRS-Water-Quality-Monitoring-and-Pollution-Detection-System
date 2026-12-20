"""Create normalized water-quality entities and extend legacy tables."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, select, insert, and_
from app.database import Base
from app import models

revision = "0001_backend_foundation"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    bind = op.get_bind()
    # SQLite rebuilds tables for nullable-column changes. A pre-existing
    # report view that references sensor_readings blocks that rebuild, so
    # save and temporarily remove SQLite views, then restore them unchanged.
    sqlite_views = []
    if bind.dialect.name == "sqlite":
        sqlite_views = list(bind.execute(sa.text(
            "SELECT name, sql FROM sqlite_master WHERE type = 'view' AND sql IS NOT NULL"
        )).mappings())
        for view in sqlite_views:
            escaped_name = view["name"].replace('"', '""')
            bind.execute(sa.text(f'DROP VIEW IF EXISTS "{escaped_name}"'))

    Base.metadata.create_all(bind=bind)
    inspector = inspect(bind)
    additions = {
        "sensor_readings": [
            sa.Column("device_id", sa.String(100), nullable=False, server_default="demo-device"),
            sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("latitude", sa.Float(), nullable=True),
            sa.Column("longitude", sa.Float(), nullable=True),
        ],
        "camera_images": [
            sa.Column("device_id", sa.String(100), nullable=False, server_default="demo-device"),
            sa.Column("filename", sa.String(255), nullable=False, server_default=""),
            sa.Column("captured_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("storage_key", sa.String(512), nullable=False, server_default=""),
            sa.Column("content_type", sa.String(100), nullable=False, server_default="image/jpeg"),
            sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("latitude", sa.Float(), nullable=True),
            sa.Column("longitude", sa.Float(), nullable=True),
            sa.Column("reading_id", sa.Integer(), nullable=True),
            sa.Column("processing_status", sa.String(30), nullable=False, server_default="uploaded"),
            sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        ],
    }
    for table, columns in additions.items():
        existing = {column["name"] for column in inspector.get_columns(table)}
        for column in columns:
            if column.name not in existing:
                op.add_column(table, column)
    # New device configurations can use arbitrary keys; the normalized
    # sensor_measurements table is authoritative, so legacy UI columns are
    # nullable for non-legacy sensor sets.
    legacy_columns = {column["name"]: column for column in inspect(bind).get_columns("sensor_readings")}
    if any(not legacy_columns[name]["nullable"] for name in ("ph", "turbidity", "tds", "temperature", "mq136")):
        with op.batch_alter_table("sensor_readings") as batch:
            for name in ("ph", "turbidity", "tds", "temperature", "mq136"):
                batch.alter_column(name, existing_type=legacy_columns[name]["type"], nullable=True)

    # Bring pre-existing rows into the normalized device/measurement/GPS tables.
    readings = Base.metadata.tables["sensor_readings"]
    measurements = Base.metadata.tables["sensor_measurements"]
    locations = Base.metadata.tables["gps_points"]
    devices = Base.metadata.tables["devices"]
    images = Base.metadata.tables["camera_images"]
    nodes = Base.metadata.tables["monitoring_nodes"]
    for row in bind.execute(select(readings.c.id, readings.c.node_id, readings.c.device_id,
                                   readings.c.ph, readings.c.turbidity, readings.c.tds,
                                   readings.c.temperature, readings.c.dissolved_oxygen,
                                   readings.c.mq136, readings.c.battery_voltage,
                                   readings.c.latitude, readings.c.longitude,
                                   readings.c.timestamp)).mappings():
        node = bind.execute(select(nodes.c.node_uid, nodes.c.latitude, nodes.c.longitude)
                            .where(nodes.c.id == row["node_id"])).mappings().first()
        device_id = node["node_uid"] if node else row["device_id"]
        latitude = row["latitude"] if row["latitude"] is not None else (node["latitude"] if node else None)
        longitude = row["longitude"] if row["longitude"] is not None else (node["longitude"] if node else None)
        bind.execute(readings.update().where(readings.c.id == row["id"]).values(
            device_id=device_id, latitude=latitude, longitude=longitude))
        if not bind.execute(select(devices.c.id).where(devices.c.id == device_id)).first():
            bind.execute(insert(devices).values(id=device_id, monitoring_node_id=row["node_id"],
                                                name=device_id, status="offline"))
        for key in ("ph", "turbidity", "tds", "temperature", "mq136", "dissolved_oxygen", "battery_voltage"):
            if row[key] is None:
                continue
            exists = bind.execute(select(measurements.c.id).where(and_(
                measurements.c.reading_id == row["id"], measurements.c.sensor_key == key))).first()
            if not exists:
                bind.execute(insert(measurements).values(reading_id=row["id"], sensor_key=key,
                                                         raw_value=row[key], class_number=None))
        if latitude is not None and longitude is not None:
            exists = bind.execute(select(locations.c.id).where(locations.c.reading_id == row["id"])).first()
            if not exists:
                bind.execute(insert(locations).values(device_id=device_id, reading_id=row["id"],
                    latitude=latitude, longitude=longitude, timestamp=row["timestamp"]))
    image_source = sa.Table("camera_images", sa.MetaData(), autoload_with=bind)
    source_capture_time = (image_source.c.timestamp if "timestamp" in image_source.c
                           else image_source.c.captured_at)
    for row in bind.execute(select(image_source.c.id, image_source.c.node_id, image_source.c.device_id,
                                   image_source.c.filename, image_source.c.captured_at,
                                   source_capture_time.label("source_capture_time"),
                                   image_source.c.image_url, image_source.c.latitude,
                                   image_source.c.longitude)).mappings():
        node = bind.execute(select(nodes.c.node_uid, nodes.c.latitude, nodes.c.longitude)
                            .where(nodes.c.id == row["node_id"])).mappings().first()
        device_id = node["node_uid"] if node else row["device_id"]
        latitude = row["latitude"] if row["latitude"] is not None else (node["latitude"] if node else None)
        longitude = row["longitude"] if row["longitude"] is not None else (node["longitude"] if node else None)
        bind.execute(images.update().where(images.c.id == row["id"]).values(
            device_id=device_id,
            filename=row["filename"] or (row["image_url"] or f"image-{row['id']}"),
            captured_at=row["captured_at"] or row["source_capture_time"],
            latitude=latitude,
            longitude=longitude,
        ))
        if device_id and not bind.execute(select(devices.c.id).where(devices.c.id == device_id)).first():
            bind.execute(insert(devices).values(id=device_id, monitoring_node_id=row["node_id"],
                                                name=device_id, status="offline"))

    captured_at_column = next(column for column in inspect(bind).get_columns("camera_images")
                              if column["name"] == "captured_at")
    if captured_at_column["nullable"]:
        with op.batch_alter_table("camera_images") as batch:
            batch.alter_column("captured_at", existing_type=captured_at_column["type"], nullable=False)

    for view in sqlite_views:
        bind.execute(sa.text(view["sql"]))

def downgrade():
    # Avoid data loss when reverting: new records may already reference these tables.
    pass
