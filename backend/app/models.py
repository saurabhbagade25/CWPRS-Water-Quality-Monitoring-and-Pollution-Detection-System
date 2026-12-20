from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text, JSON, UniqueConstraint, Index
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def _mysql_unsigned_int_id():
    return Integer().with_variant(mysql.INTEGER(unsigned=True), "mysql").with_variant(Integer(), "sqlite")


def _mysql_unsigned_big_id():
    return BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql").with_variant(Integer(), "sqlite")


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(_mysql_unsigned_int_id(), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="VIEWER", nullable=False)
    google_email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AdminEmailGrant(Base):
    """Google email addresses authorized by an administrator to receive Admin access."""
    __tablename__ = "admin_email_grants"

    email: Mapped[str] = mapped_column(String(255), primary_key=True)
    granted_by_user_id: Mapped[int | None] = mapped_column(
        _mysql_unsigned_int_id(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MonitoringNode(Base):
    __tablename__ = "monitoring_nodes"
    __table_args__ = (
        CheckConstraint("latitude BETWEEN -90 AND 90", name="chk_node_lat"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="chk_node_lon"),
    )

    id: Mapped[int] = mapped_column(_mysql_unsigned_int_id(), primary_key=True)
    node_uid: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SensorReading(Base):
    __tablename__ = "sensor_readings"
    __table_args__ = (Index("ix_sensor_readings_device_timestamp", "device_id", "timestamp"),)

    id: Mapped[int] = mapped_column(_mysql_unsigned_big_id(), primary_key=True)
    node_id: Mapped[int | None] = mapped_column(_mysql_unsigned_int_id(), ForeignKey("monitoring_nodes.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(_mysql_unsigned_int_id(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    ph: Mapped[float | None] = mapped_column(Float, nullable=True)
    turbidity: Mapped[float | None] = mapped_column(Float, nullable=True)
    tds: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    dissolved_oxygen: Mapped[float | None] = mapped_column(Float, nullable=True)
    mq136: Mapped[float | None] = mapped_column(Float, nullable=True)
    battery_voltage: Mapped[float | None] = mapped_column(Float, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    device_id: Mapped[str] = mapped_column(String(100), default="demo-device", index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class SensorDefinition(Base):
    """Per-device configurable sensor metadata and class mapping."""
    __tablename__ = "sensor_definitions"
    __table_args__ = (UniqueConstraint("device_id", "key", name="uq_device_sensor_definition_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[str] = mapped_column(String(100), index=True)
    key: Mapped[str] = mapped_column(String(80))
    label: Mapped[str] = mapped_column(String(120))
    unit: Mapped[str] = mapped_column(String(40), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    class_rules: Mapped[list] = mapped_column(JSON, default=list)


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    monitoring_node_id: Mapped[int | None] = mapped_column(_mysql_unsigned_int_id(), ForeignKey("monitoring_nodes.id", ondelete="SET NULL"), nullable=True, unique=True)
    name: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(30), default="unknown")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SensorMeasurement(Base):
    __tablename__ = "sensor_measurements"
    __table_args__ = (UniqueConstraint("reading_id", "sensor_key", name="uq_sensor_measurement_reading_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    reading_id: Mapped[int] = mapped_column(_mysql_unsigned_big_id(), ForeignKey("sensor_readings.id", ondelete="CASCADE"), index=True)
    sensor_key: Mapped[str] = mapped_column(String(80), index=True)
    raw_value: Mapped[float] = mapped_column(Float)
    class_number: Mapped[int | None] = mapped_column(Integer, nullable=True)


class GPSPoint(Base):
    __tablename__ = "gps_points"
    __table_args__ = (Index("ix_gps_points_device_timestamp", "device_id", "timestamp"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[str] = mapped_column(String(100), index=True)
    reading_id: Mapped[int | None] = mapped_column(_mysql_unsigned_big_id(), ForeignKey("sensor_readings.id"), nullable=True)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    speed: Mapped[float | None] = mapped_column(Float, nullable=True)
    altitude: Mapped[float | None] = mapped_column(Float, nullable=True)


class ModelPrediction(Base):
    __tablename__ = "model_predictions"
    __table_args__ = (Index("ix_model_predictions_reading_created", "reading_id", "created_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    reading_id: Mapped[int | None] = mapped_column(_mysql_unsigned_big_id(), ForeignKey("sensor_readings.id"), nullable=True, index=True)
    image_id: Mapped[int | None] = mapped_column(_mysql_unsigned_big_id(), ForeignKey("camera_images.id"), nullable=True, index=True)
    model_name: Mapped[str] = mapped_column(String(100))
    model_version: Mapped[str] = mapped_column(String(100))
    predicted_class: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    probabilities: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    features: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class MLModelVersion(Base):
    """Immutable metadata for a trained, device-scoped classifier artifact."""
    __tablename__ = "ml_model_versions"
    __table_args__ = (
        UniqueConstraint("device_id", "version", name="uq_ml_model_version_device_version"),
        Index("ix_ml_model_versions_device_created", "device_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[str] = mapped_column(String(100), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[str] = mapped_column(String(120), nullable=False)
    artifact_path: Mapped[str] = mapped_column(String(512), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    dataset_path: Mapped[str] = mapped_column(String(512), nullable=False)
    dataset_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    feature_order: Mapped[list] = mapped_column(JSON, nullable=False)
    labels: Mapped[list] = mapped_column(JSON, nullable=False)
    metrics: Mapped[dict] = mapped_column(JSON, nullable=False)
    class_counts: Mapped[dict] = mapped_column(JSON, nullable=False)
    sensor_config: Mapped[dict] = mapped_column(JSON, nullable=False)
    training_samples: Mapped[int] = mapped_column(Integer, nullable=False)
    trained_by_user_id: Mapped[int | None] = mapped_column(
        _mysql_unsigned_int_id(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class DeviceMLState(Base):
    """Single active-model pointer per device; model-version rows stay immutable."""
    __tablename__ = "device_ml_state"

    device_id: Mapped[str] = mapped_column(String(100), ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    active_model_version_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("ml_model_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class LegacyMLPrediction(Base):
    """Rows from the user's original MySQL ``ml_predictions`` table."""
    __tablename__ = "ml_predictions"

    id: Mapped[int] = mapped_column(_mysql_unsigned_big_id(), primary_key=True)
    sensor_reading_id: Mapped[int] = mapped_column(
        _mysql_unsigned_big_id(), ForeignKey("sensor_readings.id", ondelete="CASCADE"), index=True
    )
    prediction: Mapped[str] = mapped_column(String(100))
    confidence: Mapped[float] = mapped_column(Float)
    pollution_detected: Mapped[bool] = mapped_column(Boolean, default=False)
    pollution_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    issue: Mapped[str | None] = mapped_column(Text, nullable=True)
    solution: Mapped[str | None] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class CameraAnalysis(Base):
    __tablename__ = "camera_analyses"
    __table_args__ = (Index("ix_camera_analyses_image_created", "image_id", "created_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    image_id: Mapped[int] = mapped_column(_mysql_unsigned_big_id(), ForeignKey("camera_images.id", ondelete="CASCADE"), index=True)
    water_class: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detections: Mapped[dict] = mapped_column(JSON, default=dict)
    model_version: Mapped[str] = mapped_column(String(100), default="mock-dev-v1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class CameraDetection(Base):
    __tablename__ = "camera_detections"
    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("camera_analyses.id", ondelete="CASCADE"), index=True)
    detection_type: Mapped[str] = mapped_column(String(40), index=True)
    detected: Mapped[bool] = mapped_column(Boolean)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)


class WasteDetectionEvent(Base):
    __tablename__ = "waste_detection_events"
    __table_args__ = (Index("ix_waste_events_device_timestamp", "device_id", "timestamp"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    image_id: Mapped[int] = mapped_column(_mysql_unsigned_big_id(), ForeignKey("camera_images.id"), index=True)
    device_id: Mapped[str] = mapped_column(String(100), index=True)
    detection_type: Mapped[str] = mapped_column(String(40))
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (Index("ix_alerts_active", "status", "severity", "created_at"),)
    id: Mapped[int] = mapped_column(_mysql_unsigned_big_id(), primary_key=True)
    node_id: Mapped[int] = mapped_column(_mysql_unsigned_int_id(), ForeignKey("monitoring_nodes.id", ondelete="CASCADE"), index=True)
    sensor_reading_id: Mapped[int | None] = mapped_column(_mysql_unsigned_big_id(), ForeignKey("sensor_readings.id", ondelete="SET NULL"), nullable=True, index=True)
    severity: Mapped[str] = mapped_column(String(20), default="MEDIUM")
    parameter_name: Mapped[str] = mapped_column(String(50))
    trigger_value: Mapped[float] = mapped_column(Float)
    threshold_limit: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CameraImage(Base):
    __tablename__ = "camera_images"
    __table_args__ = (Index("ix_camera_images_device_captured", "device_id", "captured_at"),)

    id: Mapped[int] = mapped_column(_mysql_unsigned_big_id(), primary_key=True)
    node_id: Mapped[int | None] = mapped_column(_mysql_unsigned_int_id(), ForeignKey("monitoring_nodes.id", ondelete="SET NULL"), nullable=True, index=True)
    filename: Mapped[str] = mapped_column(String(255))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    device_id: Mapped[str] = mapped_column(String(100), default="demo-device", index=True)
    storage_key: Mapped[str] = mapped_column(String(512), default="")
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    detected_objects: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    content_type: Mapped[str] = mapped_column(String(100), default="image/jpeg")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    reading_id: Mapped[int | None] = mapped_column("sensor_reading_id", _mysql_unsigned_big_id(), ForeignKey("sensor_readings.id", ondelete="SET NULL"), nullable=True)
    processing_status: Mapped[str] = mapped_column(String(30), default="uploaded")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class UserSettings(Base):
    __tablename__ = "user_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(_mysql_unsigned_int_id(), ForeignKey("users.id"), unique=True)
    alert_threshold: Mapped[str] = mapped_column(String(20), default="Medium")
    sampling_rate: Mapped[int] = mapped_column(Integer, default=5)
    email_notifications: Mapped[bool] = mapped_column(Boolean, default=True)
    camera_stream_quality: Mapped[str] = mapped_column(String(30), default="Medium (720p)")
    api_endpoint: Mapped[str] = mapped_column(String(255), default="http://localhost:8000/api")
