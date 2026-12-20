import os
import uuid
import logging
from io import BytesIO
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, ConfigDict, model_validator
from PIL import Image as PILImage, UnidentifiedImageError
from typing import Annotated
from sqlalchemy import select, delete, func
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..database import get_db, SessionLocal
from ..models import (SensorReading, SensorMeasurement, GPSPoint, CameraImage, CameraAnalysis, CameraDetection, SensorDefinition, Device,
                      MonitoringNode, ModelPrediction, LegacyMLPrediction, WasteDetectionEvent, User)
from ..security import get_current_user, require_admin, require_device_key, require_device_key_for_device
from ..storage import storage
from ..ml.pipeline import (SENSOR_CONFIG, sensor_class, sensor_label, camera_label, final_label, CAMERA_CLASS_LABELS,
                           validate_sensor_mapping, analyze_image)
from ..ml.registry import (active_model_status, device_training_lock, get_active_version,
                           predict_overall, read_training_data, stage_model_version)
from ..ml.training import MAX_TRAINING_BYTES, TrainingDataError
from ..realtime import manager

router = APIRouter(tags=["devices", "ingestion", "analysis", "location"])
logger = logging.getLogger("cwprs.ml")


class DeviceReading(BaseModel):
    timestamp: datetime | None = None
    sensors: dict[str, Annotated[float, Field(allow_inf_nan=False)]]
    latitude: float | None = Field(None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(None, ge=-180, le=180, allow_inf_nan=False)
    dissolved_oxygen: float | None = Field(None, ge=0, allow_inf_nan=False)
    battery_voltage: float | None = Field(None, ge=0, allow_inf_nan=False)
    speed: float | None = Field(None, ge=0, allow_inf_nan=False)
    altitude: float | None = Field(None, allow_inf_nan=False)
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_location_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Latitude and longitude must be provided together")
        return self


class DeviceCreate(BaseModel):
    id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=160)
    latitude: float | None = Field(None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(None, ge=-180, le=180, allow_inf_nan=False)
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_location_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Latitude and longitude must be provided together")
        return self


class DevicePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=160)
    status: str | None = Field(None, min_length=1, max_length=30)
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def reject_null_updates(self):
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("PATCH fields cannot be null")
        return self


class SensorDefinitionIn(BaseModel):
    key: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=120)
    unit: str = Field(default="", max_length=40)
    rules: list[list[object]] = Field(min_length=0, max_length=5)
    model_config = ConfigDict(extra="forbid")


class DeviceSensorConfigIn(BaseModel):
    sensors: list[SensorDefinitionIn] = Field(min_length=5, max_length=5)
    model_config = ConfigDict(extra="forbid")


class SnapshotPatch(BaseModel):
    capturedAt: datetime | None = None
    waterClass: int | None = Field(default=None, ge=1, le=5)
    model_config = ConfigDict(extra="forbid")


def _utc(value):
    if value is None:
        return datetime.now(timezone.utc)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _validate_device_id(device_id: str):
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", device_id):
        raise HTTPException(422, "Device ID may contain only letters, numbers, underscore, and hyphen")


def _touch_device(db: Session, device_id: str, latitude: float | None = None,
                  longitude: float | None = None, *, name: str | None = None,
                  status: str = "online"):
    row = db.get(Device, device_id)
    if row is None:
        row = Device(id=device_id, name=name or device_id, status=status)
        db.add(row)
        db.flush()
    elif status == "online":
        row.status = "online"

    node = db.get(MonitoringNode, row.monitoring_node_id) if row.monitoring_node_id else None
    if node is None:
        node = db.scalar(select(MonitoringNode).where(MonitoringNode.node_uid == device_id))
    if node is None and latitude is not None and longitude is not None:
        if len(device_id) > 50:
            raise HTTPException(422, "Station device IDs must be 50 characters or fewer to match monitoring_nodes.node_uid")
        node = MonitoringNode(node_uid=device_id, name=name or row.name or device_id,
                              latitude=latitude, longitude=longitude, is_active=True)
        db.add(node)
        db.flush()
    if node is not None and row.monitoring_node_id != node.id:
        row.monitoring_node_id = node.id
    return row


def _device_sensor_config(db: Session, device_id: str):
    rows = db.scalars(select(SensorDefinition).where(SensorDefinition.device_id == device_id)).all()
    if not rows:
        return SENSOR_CONFIG
    if len(rows) != 5 or {row.key for row in rows} != set(SENSOR_CONFIG):
        raise HTTPException(409, "Device sensor configuration must contain the five configured sensor keys")
    return {row.key: {"label": row.label, "unit": row.unit, "rules": row.class_rules} for row in rows}


def _reading_dict(db, reading):
    measurements = db.scalars(select(SensorMeasurement).where(SensorMeasurement.reading_id == reading.id)).all()
    return {m.sensor_key: {"rawValue": m.raw_value, "class": m.class_number,
                           "classLabel": sensor_label(m.sensor_key, m.class_number)} for m in measurements}


def _public_image_url(request: Request, image: CameraImage):
    if image.image_url:
        if image.image_url.startswith(("http://", "https://")):
            return image.image_url
        return str(request.base_url).rstrip("/") + "/" + image.image_url.lstrip("/")
    return str(request.base_url) + "media/" + (image.storage_key or image.filename)


@router.get("/devices")
def list_devices(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rows = db.scalars(select(Device).order_by(Device.id)).all()
    return [{"id": row.id, "name": row.name, "status": "online" if db.scalar(select(SensorReading.id).where(SensorReading.device_id == row.id, SensorReading.timestamp >= datetime.now(timezone.utc)-timedelta(minutes=5)).limit(1)) else "offline"} for row in rows]


@router.post("/devices", status_code=201)
def create_device(data: DeviceCreate, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    if db.get(Device, data.id): raise HTTPException(409, "Device already exists")
    device = _touch_device(db, data.id, data.latitude, data.longitude, name=data.name, status="offline")
    db.commit()
    return {"id": device.id, "name": device.name, "status": device.status}


@router.get("/devices/{device_id}")
def get_device(device_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    latest = db.scalar(select(SensorReading).where(SensorReading.device_id == device_id).order_by(SensorReading.timestamp.desc()).limit(1))
    device = db.get(Device, device_id)
    if latest is None and device is None:
        raise HTTPException(404, "Device not found")
    online = latest is not None and _utc(latest.timestamp) >= datetime.now(timezone.utc)-timedelta(minutes=5)
    return {"id": device_id, "name": device.name if device else device_id, "status": "online" if online else "offline", "lastSeen": latest.timestamp if latest else None}


@router.patch("/devices/{device_id}")
def patch_device(device_id: str, data: DevicePatch, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    device = db.get(Device, device_id)
    if device is None: raise HTTPException(404, "Device not found")
    for key, value in data.model_dump(exclude_unset=True).items(): setattr(device, key, value)
    db.commit()
    return {"id": device.id, "name": device.name, "status": device.status}


@router.get("/devices/{device_id}/sensor-config")
def get_sensor_config(device_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    if db.get(Device, device_id) is None:
        raise HTTPException(404, "Device not found")
    configuration = _device_sensor_config(db, device_id)
    return {"deviceId": device_id, "sensors": [{"key": key, **value} for key, value in configuration.items()]}


@router.get("/devices/{device_id}/classification-model")
def get_classification_model(device_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    if db.get(Device, device_id) is None:
        raise HTTPException(404, "Device not found")
    return active_model_status(db, device_id, _device_sensor_config(db, device_id))


@router.post("/devices/{device_id}/training-data", status_code=201)
def upload_training_data(
    device_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    """Validate labeled examples, evaluate and activate a versioned Random Forest."""
    _validate_device_id(device_id)
    if db.get(Device, device_id) is None:
        raise HTTPException(404, "Device not found")
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(415, "Upload a UTF-8 .csv file with real sensor readings and overall labels")
    contents = file.file.read(MAX_TRAINING_BYTES + 1)
    if len(contents) > MAX_TRAINING_BYTES:
        raise HTTPException(413, "Training CSV must be 20 MB or smaller")

    created_files = []
    try:
        with device_training_lock(device_id):
            sensor_config = _device_sensor_config(db, device_id)
            model_version, created_files = stage_model_version(
                db,
                device_id=device_id,
                csv_bytes=contents,
                sensor_config=sensor_config,
                trained_by_user_id=user.id,
            )
            db.commit()
            db.refresh(model_version)
    except TrainingDataError as exc:
        db.rollback()
        for path in created_files:
            path.unlink(missing_ok=True)
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        db.rollback()
        for path in created_files:
            path.unlink(missing_ok=True)
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:
        db.rollback()
        for path in created_files:
            path.unlink(missing_ok=True)
        logger.exception("Failed to stage model training for device %s", device_id)
        raise HTTPException(500, "Training failed; the previous active model was retained") from exc
    finally:
        file.file.close()

    return {
        "deviceId": device_id,
        "modelVersion": model_version.version,
        "trainingSamples": model_version.training_samples,
        "classCounts": model_version.class_counts,
        "metrics": model_version.metrics,
        "provisional": not bool((sensor_config.get("mq136") or {}).get("rules")),
        "model": active_model_status(db, device_id, sensor_config),
    }


@router.put("/devices/{device_id}/sensor-config")
def update_sensor_config(device_id: str, data: DeviceSensorConfigIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    if db.get(Device, device_id) is None:
        raise HTTPException(404, "Device not found")
    keys = [sensor.key for sensor in data.sensors]
    if len(set(keys)) != 5 or set(keys) != set(SENSOR_CONFIG):
        raise HTTPException(422, "Supply exactly one mapping for each configured sensor key")
    for sensor in data.sensors:
        try:
            validate_sensor_mapping(sensor.key, {"rules": [list(rule) for rule in sensor.rules]})
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    sensor_config = {
        sensor.key: {"label": sensor.label, "unit": sensor.unit, "rules": [list(rule) for rule in sensor.rules]}
        for sensor in data.sensors
    }
    created_files = []
    try:
        with device_training_lock(device_id):
            active_version = get_active_version(db, device_id)
            staged_version = None
            if active_version is not None:
                training_data = read_training_data(active_version)
                staged_version, created_files = stage_model_version(
                    db,
                    device_id=device_id,
                    csv_bytes=training_data,
                    sensor_config=sensor_config,
                    trained_by_user_id=_.id,
                )

            db.execute(delete(SensorDefinition).where(SensorDefinition.device_id == device_id))
            for sensor in data.sensors:
                db.add(SensorDefinition(device_id=device_id, key=sensor.key, label=sensor.label,
                                        unit=sensor.unit, class_rules=[list(rule) for rule in sensor.rules]))
            db.commit()
    except TrainingDataError as exc:
        db.rollback()
        for path in created_files:
            path.unlink(missing_ok=True)
        raise HTTPException(422, f"New ranges could not be retrained against the active labeled data: {exc}") from exc
    except RuntimeError as exc:
        db.rollback()
        for path in created_files:
            path.unlink(missing_ok=True)
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:
        db.rollback()
        for path in created_files:
            path.unlink(missing_ok=True)
        logger.exception("Failed to update classification settings for device %s", device_id)
        raise HTTPException(500, "Classification settings were not changed; the previous model remains active") from exc

    return {
        "deviceId": device_id,
        "sensors": [{"key": key, **value} for key, value in sensor_config.items()],
        "modelRetrained": staged_version is not None,
        "model": active_model_status(db, device_id, sensor_config),
    }


@router.post("/devices/{device_id}/sensor-readings", status_code=201, dependencies=[Depends(require_device_key_for_device)])
async def ingest_device_reading(device_id: str, data: DeviceReading, db: Session = Depends(get_db)):
    _validate_device_id(device_id)
    device_config = _device_sensor_config(db, device_id)
    if len(data.sensors) != 5:
        raise HTTPException(422, "Exactly five configured sensor readings are required")
    if set(data.sensors) != set(device_config):
        raise HTTPException(422, "Sensor keys must match SENSOR_CONFIG_JSON")
    classes = {}
    try:
        classes = {
            key: sensor_class(key, value, device_config) if device_config[key].get("rules") else None
            for key, value in data.sensors.items()
        }
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    legacy = {key: data.sensors.get(key) for key in ("ph", "turbidity", "tds", "temperature", "mq136")}
    device = _touch_device(db, device_id, data.latitude, data.longitude)
    latitude = data.latitude if data.latitude is not None else None
    longitude = data.longitude if data.longitude is not None else None
    node = db.get(MonitoringNode, device.monitoring_node_id) if device.monitoring_node_id else None
    if latitude is None and node is not None:
        latitude, longitude = node.latitude, node.longitude
    reading = SensorReading(**legacy, dissolved_oxygen=data.dissolved_oxygen,
                            battery_voltage=data.battery_voltage, node_id=device.monitoring_node_id,
                            timestamp=_utc(data.timestamp), latitude=latitude,
                            longitude=longitude, device_id=device_id, is_demo=False)
    db.add(reading)
    db.flush()
    for key, value in data.sensors.items():
        db.add(SensorMeasurement(reading_id=reading.id, sensor_key=key, raw_value=value, class_number=classes[key]))
    for key, value in (("dissolved_oxygen", data.dissolved_oxygen), ("battery_voltage", data.battery_voltage)):
        if value is not None:
            db.add(SensorMeasurement(reading_id=reading.id, sensor_key=key, raw_value=value, class_number=None))
    if data.latitude is not None and data.longitude is not None:
        db.add(GPSPoint(device_id=device_id, reading_id=reading.id, latitude=data.latitude,
                        longitude=data.longitude, timestamp=reading.timestamp, speed=data.speed, altitude=data.altitude))
    prediction = None
    prediction_details = None
    model_status = "not-trained"
    try:
        inferred = predict_overall(db, device_id, data.sensors, device_config)
        if inferred is not None:
            prediction, prediction_details = inferred
            model_status = "provisional" if not prediction_details["mq136Calibrated"] else "ready"
            db.add(ModelPrediction(
                reading_id=reading.id,
                model_name="final-water-quality-random-forest",
                model_version=prediction.model_version,
                predicted_class=prediction.predicted_class,
                confidence=prediction.confidence,
                probabilities=prediction.probabilities,
                features=prediction_details,
                is_demo=reading.is_demo,
            ))
    except Exception:
        model_status = "unavailable"
        logger.exception("Random Forest inference failed for device %s; saving reading without a model result", device_id)
    db.commit()
    final_output = ({"predictedClass": prediction.predicted_class, "predictedLabel": final_label(prediction.predicted_class),
                     "confidence": prediction.confidence, "probabilities": prediction.probabilities,
                     "modelVersion": prediction.model_version, "isProvisional": not prediction_details["mq136Calibrated"],
                     "isDemo": reading.is_demo} if prediction else None)
    await manager.publish("sensor.reading.created", {"deviceId": device_id, "readingId": reading.id, "timestamp": reading.timestamp.isoformat(), "isDemo": reading.is_demo, "sensors": _reading_dict(db, reading), "sensorModel": None, "finalModel": final_output, "modelStatus": model_status})
    if data.latitude is not None:
        await manager.publish("gps.position.created", {"deviceId": device_id, "latitude": data.latitude, "longitude": data.longitude, "timestamp": reading.timestamp.isoformat()})
    return {"id": reading.id, "deviceId": device_id, "timestamp": reading.timestamp, "sensorClasses": classes,
            "sensorModel": None, "finalModel": final_output, "modelStatus": model_status}


@router.get("/devices/{device_id}/sensor-readings")
def list_readings(device_id: str, hours: int = Query(24, ge=1, le=720), limit: int = Query(500, ge=1, le=5000), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rows = db.scalars(select(SensorReading).where(SensorReading.device_id == device_id, SensorReading.timestamp >= datetime.now(timezone.utc)-timedelta(hours=hours)).order_by(SensorReading.timestamp.asc()).limit(limit)).all()
    return [{"id": r.id, "timestamp": r.timestamp, "sensors": _reading_dict(db, r), "location": {"latitude": r.latitude, "longitude": r.longitude}, "isDemo": r.is_demo} for r in rows]


@router.get("/devices/{device_id}/latest-reading")
def latest_device_reading(device_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    r = db.scalar(select(SensorReading).where(SensorReading.device_id == device_id).order_by(SensorReading.timestamp.desc()).limit(1))
    if r is None: raise HTTPException(404, "No readings for device")
    return {"id": r.id, "timestamp": r.timestamp, "sensors": _reading_dict(db, r), "location": {"latitude": r.latitude, "longitude": r.longitude}, "isDemo": r.is_demo}


@router.get("/devices/{device_id}/prediction-history")
def prediction_history(device_id: str, limit: int = Query(100, ge=1, le=500),
                       offset: int = Query(0, ge=0), db: Session = Depends(get_db),
                       _: User = Depends(get_current_user)):
    reading_filter = SensorReading.device_id == device_id
    total = db.scalar(select(func.count()).select_from(SensorReading).where(reading_filter)) or 0
    readings = db.scalars(select(SensorReading).where(
        reading_filter,
    ).order_by(SensorReading.timestamp.desc(), SensorReading.id.desc()).offset(offset).limit(limit)).all()
    if not readings:
        return {"items": [], "total": total, "limit": limit, "offset": offset}
    reading_ids = [reading.id for reading in readings]
    sensor_values = {}
    measurements = db.scalars(select(SensorMeasurement).where(
        SensorMeasurement.reading_id.in_(reading_ids),
    ).order_by(SensorMeasurement.reading_id, SensorMeasurement.id)).all()
    for measurement in measurements:
        sensor_values.setdefault(measurement.reading_id, {})[measurement.sensor_key] = {
            "rawValue": measurement.raw_value,
            "class": measurement.class_number,
            "classLabel": sensor_label(measurement.sensor_key, measurement.class_number),
        }
    model_names = ("sensor-random-forest", "camera-vision", "final-water-quality-random-forest")
    predictions = db.scalars(select(ModelPrediction).where(
        ModelPrediction.reading_id.in_(reading_ids),
        ModelPrediction.model_name.in_(model_names),
    ).order_by(ModelPrediction.created_at.desc())).all()
    by_reading = {}
    model_keys = {
        "sensor-random-forest": "sensorModel",
        "camera-vision": "cameraModel",
        "final-water-quality-random-forest": "finalModel",
    }
    for prediction in predictions:
        target = by_reading.setdefault(prediction.reading_id, {})
        key = model_keys[prediction.model_name]
        if key not in target:
            target[key] = {
                "predictedClass": prediction.predicted_class,
                "predictedLabel": camera_label(prediction.predicted_class) if key == "cameraModel" else final_label(prediction.predicted_class) if key == "finalModel" else None,
                "confidence": prediction.confidence,
                "probabilities": prediction.probabilities,
                "modelVersion": prediction.model_version,
                "isDemo": prediction.is_demo,
            }
            if key == "finalModel":
                target["finalInputs"] = prediction.features
                target["finalModel"]["isProvisional"] = not bool((prediction.features or {}).get("mq136Calibrated", False))
    legacy_predictions = db.scalars(select(LegacyMLPrediction).where(
        LegacyMLPrediction.sensor_reading_id.in_(reading_ids),
    ).order_by(LegacyMLPrediction.timestamp.desc())).all()
    legacy_by_reading = {}
    for prediction in legacy_predictions:
        legacy_by_reading.setdefault(prediction.sensor_reading_id, {
            "prediction": prediction.prediction,
            "confidence": float(prediction.confidence),
            "pollutionDetected": prediction.pollution_detected,
            "pollutionType": prediction.pollution_type,
            "issue": prediction.issue,
            "solution": prediction.solution,
            "timestamp": prediction.timestamp,
            "sourceTable": "ml_predictions",
            "isDemo": None,
        })
    items = [{
        "id": reading.id,
        "deviceId": reading.device_id,
        "timestamp": reading.timestamp,
        "sensors": sensor_values.get(reading.id, {}),
        "location": {"latitude": reading.latitude, "longitude": reading.longitude},
        "sensorModel": by_reading.get(reading.id, {}).get("sensorModel"),
        "cameraModel": by_reading.get(reading.id, {}).get("cameraModel"),
        "finalModel": by_reading.get(reading.id, {}).get("finalModel"),
        "finalInputs": by_reading.get(reading.id, {}).get("finalInputs"),
        "legacyPrediction": legacy_by_reading.get(reading.id),
        "isDemo": reading.is_demo,
    } for reading in readings]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post("/devices/{device_id}/location", status_code=201, dependencies=[Depends(require_device_key_for_device)])
async def ingest_location(device_id: str, latitude: float = Query(..., ge=-90, le=90, allow_inf_nan=False), longitude: float = Query(..., ge=-180, le=180, allow_inf_nan=False), timestamp: datetime | None = None, speed: float | None = Query(None, ge=0, allow_inf_nan=False), altitude: float | None = Query(None, allow_inf_nan=False), db: Session = Depends(get_db)):
    point = GPSPoint(device_id=device_id, latitude=latitude, longitude=longitude, timestamp=_utc(timestamp), speed=speed, altitude=altitude)
    _validate_device_id(device_id); _touch_device(db, device_id, latitude, longitude)
    db.add(point); db.commit(); db.refresh(point)
    await manager.publish("gps.position.created", {"deviceId": device_id, "latitude": latitude, "longitude": longitude, "timestamp": point.timestamp.isoformat()})
    return {"id": point.id, "deviceId": device_id, "latitude": latitude, "longitude": longitude, "timestamp": point.timestamp}


@router.get("/devices/{device_id}/location")
def current_location(device_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    point = db.scalar(select(GPSPoint).where(GPSPoint.device_id == device_id).order_by(GPSPoint.timestamp.desc()).limit(1))
    if point is None: raise HTTPException(404, "No location for device")
    reading = db.get(SensorReading, point.reading_id) if point.reading_id is not None else None
    return {"deviceId": device_id, "latitude": point.latitude, "longitude": point.longitude, "timestamp": point.timestamp, "speed": point.speed, "altitude": point.altitude, "isDemo": bool(reading and reading.is_demo)}


@router.get("/devices/{device_id}/location-history")
def location_history(device_id: str, hours: int = Query(24, ge=1, le=24*365), all_history: bool = Query(False, alias="all"), limit: int = Query(100, ge=1, le=5000), offset: int = Query(0, ge=0), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    stmt = select(GPSPoint, SensorReading.is_demo).outerjoin(SensorReading, GPSPoint.reading_id == SensorReading.id).where(GPSPoint.device_id == device_id)
    if not all_history:
        stmt = stmt.where(GPSPoint.timestamp >= datetime.now(timezone.utc)-timedelta(hours=hours))
    rows = db.execute(stmt.order_by(GPSPoint.timestamp.desc(), GPSPoint.id.desc()).offset(offset).limit(limit)).all()
    return [{"latitude": p.latitude, "longitude": p.longitude, "timestamp": p.timestamp, "speed": p.speed, "altitude": p.altitude, "isDemo": bool(is_demo)} for p, is_demo in rows]


@router.get("/devices/{device_id}/route")
def route(device_id: str, start: datetime | None = None, end: datetime | None = None, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    stmt = select(GPSPoint, SensorReading.is_demo).outerjoin(SensorReading, GPSPoint.reading_id == SensorReading.id).where(GPSPoint.device_id == device_id)
    if start: stmt = stmt.where(GPSPoint.timestamp >= _utc(start))
    if end: stmt = stmt.where(GPSPoint.timestamp <= _utc(end))
    rows = db.execute(stmt.order_by(GPSPoint.timestamp.asc())).all()
    return {"deviceId": device_id, "points": [{"latitude": p.latitude, "longitude": p.longitude, "timestamp": p.timestamp, "isDemo": bool(is_demo)} for p, is_demo in rows]}


ALLOWED = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_BYTES = 5 * 1024 * 1024


async def _persist_uploaded_image(request: Request, device_id: str, file: UploadFile, timestamp: datetime | None, latitude: float | None, longitude: float | None, reading_id: int | None, db: Session):
    _validate_device_id(device_id)
    extension = ALLOWED.get(file.content_type or "")
    if not extension: raise HTTPException(415, "Only JPEG, PNG, or WebP images are allowed")
    content = await file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES: raise HTTPException(413, "Image too large (maximum 5 MB)")
    if not content: raise HTTPException(422, "Image file is empty")
    signatures = {
        "image/jpeg": content.startswith(b"\xff\xd8\xff"),
        "image/png": content.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/webp": len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP",
    }
    if not signatures.get(file.content_type or ""):
        raise HTTPException(415, "Image content does not match its declared file type")
    if (latitude is None) != (longitude is None):
        raise HTTPException(422, "Latitude and longitude must be provided together")
    if reading_id is not None:
        reading = db.get(SensorReading, reading_id)
        if reading is None or reading.device_id != device_id:
            raise HTTPException(404, "Related sensor reading was not found for this device")
        if latitude is None:
            latitude, longitude = reading.latitude, reading.longitude
    try:
        with PILImage.open(BytesIO(content)) as decoded:
            if decoded.format != {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}[file.content_type]:
                raise HTTPException(415, "Image content does not match its declared file type")
            if decoded.width * decoded.height > 50_000_000:
                raise HTTPException(413, "Image dimensions exceed the 50 megapixel limit")
            decoded.verify()
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError, PILImage.DecompressionBombError) as exc:
        raise HTTPException(415, "Uploaded image is corrupt or unsupported") from exc
    key = f"{device_id}/{uuid.uuid4().hex}{extension}"
    storage.upload(key, content)
    device = _touch_device(db, device_id, latitude, longitude)
    node = db.get(MonitoringNode, device.monitoring_node_id) if device.monitoring_node_id else None
    if latitude is None and node is not None:
        latitude, longitude = node.latitude, node.longitude
    img = CameraImage(filename=key.split("/")[-1], storage_key=key, image_url=storage.get_url(key), device_id=device_id, content_type=file.content_type,
                      node_id=device.monitoring_node_id, size_bytes=len(content), captured_at=_utc(timestamp), latitude=latitude,
                      longitude=longitude, reading_id=reading_id)
    db.add(img)
    try:
        db.commit()
        db.refresh(img)
    except Exception as exc:
        db.rollback()
        storage.delete(key)
        raise HTTPException(503, "Image metadata could not be saved; retry the upload") from exc
    await manager.publish("camera.image.created", {"imageId": img.id, "deviceId": device_id, "timestamp": img.captured_at.isoformat(), "imageUrl": _public_image_url(request, img), "isDemo": img.is_demo})
    return {"id": img.id, "deviceId": device_id, "storageKey": key, "imageUrl": _public_image_url(request, img), "capturedAt": img.captured_at}


@router.post("/devices/{device_id}/images", status_code=201, dependencies=[Depends(require_device_key_for_device)])
async def upload_device_image(device_id: str, request: Request, file: UploadFile = File(...), timestamp: datetime | None = None, latitude: float | None = Query(None, ge=-90, le=90, allow_inf_nan=False), longitude: float | None = Query(None, ge=-180, le=180, allow_inf_nan=False), reading_id: int | None = None, db: Session = Depends(get_db)):
    return await _persist_uploaded_image(request, device_id, file, timestamp, latitude, longitude, reading_id, db)


@router.post("/camera/upload", status_code=201, dependencies=[Depends(require_device_key)])
async def upload_legacy_image(request: Request, file: UploadFile = File(...), device_id: str = "demo-device", timestamp: datetime | None = None, latitude: float | None = Query(None, ge=-90, le=90, allow_inf_nan=False), longitude: float | None = Query(None, ge=-180, le=180, allow_inf_nan=False), reading_id: int | None = None, db: Session = Depends(get_db)):
    return await _persist_uploaded_image(request, device_id, file, timestamp, latitude, longitude, reading_id, db)


@router.post("/camera/snapshot", status_code=201)
async def upload_user_snapshot(
    request: Request,
    device_id: str = Form(..., min_length=1, max_length=100),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Save a browser-captured camera frame to the selected device's history."""
    return await _persist_uploaded_image(request, device_id, file, None, None, None, None, db)


@router.get("/devices/{device_id}/images")
def list_images(device_id: str, request: Request, limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    images = db.scalars(select(CameraImage).where(CameraImage.device_id == device_id).order_by(CameraImage.captured_at.desc()).limit(limit)).all()
    return [{"id": i.id, "capturedAt": i.captured_at, "imageUrl": _public_image_url(request, i), "latitude": i.latitude, "longitude": i.longitude, "processingStatus": i.processing_status, "isDemo": i.is_demo} for i in images]


@router.get("/devices/{device_id}/image-history")
def image_history(device_id: str, request: Request, limit: int = Query(24, ge=1, le=100), offset: int = Query(0, ge=0), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    image_filter = CameraImage.device_id == device_id
    total = db.scalar(select(func.count()).select_from(CameraImage).where(image_filter)) or 0
    images = db.scalars(select(CameraImage).where(image_filter)
                        .order_by(CameraImage.captured_at.desc(), CameraImage.id.desc())
                        .offset(offset).limit(limit)).all()
    items = [{"id": image.id, "deviceId": image.device_id, "capturedAt": image.captured_at,
              "imageUrl": _public_image_url(request, image), "latitude": image.latitude,
              "longitude": image.longitude, "processingStatus": image.processing_status,
              "isDemo": image.is_demo,
              "waterClass": (db.scalar(select(CameraAnalysis.water_class).where(CameraAnalysis.image_id == image.id).order_by(CameraAnalysis.created_at.desc()).limit(1))),
              "waterClassLabel": camera_label(db.scalar(select(CameraAnalysis.water_class).where(CameraAnalysis.image_id == image.id).order_by(CameraAnalysis.created_at.desc()).limit(1)))} for image in images]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/images/{image_id}")
def get_image(image_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    img = db.get(CameraImage, image_id)
    if img is None: raise HTTPException(404, "Image not found")
    return {"id": img.id, "deviceId": img.device_id, "capturedAt": img.captured_at, "imageUrl": _public_image_url(request, img), "latitude": img.latitude, "longitude": img.longitude, "processingStatus": img.processing_status, "isDemo": img.is_demo}


@router.patch("/images/{image_id}")
def update_image(
    image_id: int,
    data: SnapshotPatch,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    image = db.get(CameraImage, image_id)
    if image is None:
        raise HTTPException(404, "Snapshot not found")
    updates = data.model_dump(exclude_unset=True)
    if "capturedAt" in updates:
        if updates["capturedAt"] is None:
            raise HTTPException(422, "Capture time cannot be empty")
        image.captured_at = _utc(updates["capturedAt"])
    if "waterClass" in updates:
        analysis = db.scalar(select(CameraAnalysis).where(CameraAnalysis.image_id == image.id).order_by(CameraAnalysis.created_at.desc()).limit(1))
        if analysis is None:
            analysis = CameraAnalysis(image_id=image.id, water_class=updates["waterClass"],
                                      detections={"waterClass": updates["waterClass"], "manualOverride": True},
                                      model_version="admin-manual", is_demo=image.is_demo)
            db.add(analysis)
        else:
            analysis.water_class = updates["waterClass"]
            analysis.detections = {**(analysis.detections or {}), "waterClass": updates["waterClass"], "manualOverride": True}
        for prediction in db.scalars(select(ModelPrediction).where(ModelPrediction.image_id == image.id)).all():
            if prediction.model_name == "camera-vision":
                prediction.predicted_class = updates["waterClass"]
                prediction.features = {**(prediction.features or {}), "waterClass": updates["waterClass"], "manualOverride": True}
                prediction.model_version = "admin-manual"
            elif prediction.model_name == "final-water-quality-random-forest":
                db.delete(prediction)
    db.commit()
    db.refresh(image)
    return {"id": image.id, "capturedAt": image.captured_at,
            "waterClass": db.scalar(select(CameraAnalysis.water_class).where(CameraAnalysis.image_id == image.id).order_by(CameraAnalysis.created_at.desc()).limit(1)),
            "processingStatus": image.processing_status}


@router.delete("/images/{image_id}", status_code=204)
def delete_image(image_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    image = db.get(CameraImage, image_id)
    if image is None:
        raise HTTPException(404, "Snapshot not found")
    key = image.storage_key or image.filename
    analyses = db.scalars(select(CameraAnalysis).where(CameraAnalysis.image_id == image.id)).all()
    analysis_ids = [analysis.id for analysis in analyses]
    if analysis_ids:
        for detection in db.scalars(select(CameraDetection).where(CameraDetection.analysis_id.in_(analysis_ids))).all():
            db.delete(detection)
        for analysis in analyses:
            db.delete(analysis)
    for prediction in db.scalars(select(ModelPrediction).where(ModelPrediction.image_id == image.id)).all():
        db.delete(prediction)
    for event in db.scalars(select(WasteDetectionEvent).where(WasteDetectionEvent.image_id == image.id)).all():
        db.delete(event)
    db.delete(image)
    db.commit()
    try:
        storage.delete(key)
    except (ValueError, OSError):
        pass


def _analyze(db: Session, image: CameraImage, result: dict):
    version = result.pop("modelVersion", "unknown")
    mock = result.pop("mock", False)
    water_class = result.get("waterClass")
    if water_class is not None and water_class not in range(1, len(CAMERA_CLASS_LABELS) + 1): raise HTTPException(502, "Vision provider returned invalid camera surface class")
    is_demo = image.is_demo or mock or version.startswith("mock-")
    analysis = CameraAnalysis(image_id=image.id, water_class=water_class, detections=result, model_version=version, is_demo=is_demo)
    image.processing_status = "analyzed"
    db.add(analysis); db.flush()
    for key in ("algae", "plant", "microorganism", "garbage", "plastic"):
        db.add(CameraDetection(analysis_id=analysis.id, detection_type=key,
                               detected=bool(result.get(key+"Detected", False)),
                               confidence=result.get(key+"Confidence")))
    db.add(ModelPrediction(image_id=image.id, reading_id=image.reading_id, model_name="camera-vision",
                           model_version=version, predicted_class=water_class,
                           confidence=result.get("waterConfidence"), features=result, is_demo=is_demo))
    for detection, confidence_key in (("garbage", "garbageConfidence"), ("plastic", "plasticConfidence")):
        if result.get(detection+"Detected"):
            db.add(WasteDetectionEvent(image_id=image.id, device_id=image.device_id, detection_type=detection,
                    confidence=result.get(confidence_key), latitude=image.latitude, longitude=image.longitude,
                    timestamp=image.captured_at, is_demo=is_demo))
    # Camera classification remains an independent image result. The overall
    # water-quality Random Forest is trained from the five sensor readings and
    # is produced when those readings are ingested.
    return analysis, result


@router.post("/images/{image_id}/analyze")
async def analyze_image_route(image_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    image = db.get(CameraImage, image_id)
    if image is None: raise HTTPException(404, "Image not found")
    try:
        result = await run_in_threadpool(analyze_image, storage.path(image.storage_key or image.filename))
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(502, f"Vision inference provider returned invalid output: {exc}") from exc
    analysis, result = _analyze(db, image, result); db.commit()
    await manager.publish("camera.analysis.completed", {"imageId": image.id, "analysisId": analysis.id, "results": result, "isDemo": analysis.is_demo})
    events = db.scalars(select(WasteDetectionEvent).where(WasteDetectionEvent.image_id == image.id)).all()
    for event in events:
        await manager.publish("waste.detected", {"eventId": event.id, "imageId": event.image_id, "deviceId": event.device_id, "detectionType": event.detection_type, "confidence": event.confidence, "latitude": event.latitude, "longitude": event.longitude, "timestamp": event.timestamp.isoformat(), "isDemo": event.is_demo})
    final_prediction = db.scalar(select(ModelPrediction).where(ModelPrediction.image_id == image.id, ModelPrediction.model_name == "final-water-quality-random-forest").order_by(ModelPrediction.created_at.desc()).limit(1))
    if final_prediction:
        await manager.publish("water-quality.classified", {"predictionId": final_prediction.id, "deviceId": image.device_id, "readingId": image.reading_id, "predictedClass": final_prediction.predicted_class, "confidence": final_prediction.confidence, "modelVersion": final_prediction.model_version, "timestamp": final_prediction.created_at.isoformat(), "isDemo": final_prediction.is_demo})
    return {"id": analysis.id, "imageId": image.id, "waterClass": analysis.water_class,
            "waterClassLabel": camera_label(analysis.water_class), **result,
            "modelVersion": analysis.model_version, "isDemo": analysis.is_demo}


@router.get("/images/{image_id}/analysis")
def get_analysis(image_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    a = db.scalar(select(CameraAnalysis).where(CameraAnalysis.image_id == image_id).order_by(CameraAnalysis.created_at.desc()).limit(1))
    if a is None: raise HTTPException(404, "Image has not been analyzed")
    return {"id": a.id, "imageId": image_id, "waterClass": a.water_class,
            "waterClassLabel": camera_label(a.water_class), **a.detections,
            "modelVersion": a.model_version, "createdAt": a.created_at, "isDemo": a.is_demo}


@router.get("/devices/{device_id}/waste-events")
def waste_events(device_id: str, limit: int = Query(100, ge=1, le=1000), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rows = db.scalars(select(WasteDetectionEvent).where(WasteDetectionEvent.device_id == device_id).order_by(WasteDetectionEvent.timestamp.desc()).limit(limit)).all()
    return [{"id": e.id, "imageId": e.image_id, "detectionType": e.detection_type, "confidence": e.confidence, "latitude": e.latitude, "longitude": e.longitude, "timestamp": e.timestamp, "isDemo": e.is_demo} for e in rows]


@router.get("/waste-events/{event_id}")
def get_waste_event(event_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    e = db.get(WasteDetectionEvent, event_id)
    if e is None: raise HTTPException(404, "Waste event not found")
    image = db.get(CameraImage, e.image_id)
    return {"id": e.id, "imageId": e.image_id, "imageUrl": _public_image_url(request, image), "deviceId": e.device_id, "detectionType": e.detection_type, "confidence": e.confidence, "latitude": e.latitude, "longitude": e.longitude, "timestamp": e.timestamp, "isDemo": e.is_demo}


def _water_quality_rows(device_id, limit, db):
    stmt = select(ModelPrediction).join(SensorReading, ModelPrediction.reading_id == SensorReading.id).where(SensorReading.device_id == device_id, ModelPrediction.model_name == "final-water-quality-random-forest").order_by(ModelPrediction.created_at.desc()).limit(limit)
    return [{"id": p.id, "deviceId": device_id, "timestamp": p.created_at,
             "class": p.predicted_class, "label": final_label(p.predicted_class),
             "confidence": p.confidence, "probabilities": p.probabilities,
             "modelName": p.model_name, "modelVersion": p.model_version,
             "isProvisional": not bool((p.features or {}).get("mq136Calibrated", False)),
             "isDemo": p.is_demo} for p in db.scalars(stmt).all()]


def _analysis_cycle_out(prediction: ModelPrediction, device_id: str, db: Session, base_url: str):
    reading = db.get(SensorReading, prediction.reading_id)
    if reading is None or reading.device_id != device_id:
        raise HTTPException(404, "Analysis cycle not found")
    image = db.get(CameraImage, prediction.image_id) if prediction.image_id is not None else None
    sensor_prediction = db.scalar(select(ModelPrediction).where(
        ModelPrediction.reading_id == reading.id,
        ModelPrediction.model_name == "sensor-random-forest",
    ).order_by(ModelPrediction.created_at.desc()).limit(1))
    camera_analysis = db.scalar(select(CameraAnalysis).where(
        CameraAnalysis.image_id == image.id,
    ).order_by(CameraAnalysis.created_at.desc()).limit(1)) if image else None
    gps = db.scalar(select(GPSPoint).where(GPSPoint.reading_id == reading.id).order_by(GPSPoint.timestamp.desc()).limit(1))
    latitude = reading.latitude if reading.latitude is not None else (gps.latitude if gps else None)
    longitude = reading.longitude if reading.longitude is not None else (gps.longitude if gps else None)
    camera = None
    if camera_analysis is not None:
        camera = {
            "imageId": image.id,
            "imageUrl": (image.image_url if image.image_url and image.image_url.startswith(("http://", "https://")) else base_url.rstrip("/") + "/" + (image.image_url.lstrip("/") if image.image_url else "media/" + (image.storage_key or image.filename))),
            "waterClass": camera_analysis.water_class,
            "surfaceLabel": camera_label(camera_analysis.water_class),
            **camera_analysis.detections,
            "modelVersion": camera_analysis.model_version,
            "isDemo": camera_analysis.is_demo,
        }
    return {
        "deviceId": device_id,
        "timestamp": prediction.created_at,
        "location": {"latitude": latitude, "longitude": longitude},
        "sensors": _reading_dict(db, reading),
        "sensorModel": ({"predictedClass": sensor_prediction.predicted_class,
                         "confidence": sensor_prediction.confidence,
                         "modelVersion": sensor_prediction.model_version,
                         "isDemo": sensor_prediction.is_demo} if sensor_prediction else None),
        "cameraAnalysis": camera,
        "finalModel": {"predictedClass": prediction.predicted_class,
                       "predictedLabel": final_label(prediction.predicted_class),
                       "confidence": prediction.confidence,
                       "probabilities": prediction.probabilities,
                       "modelVersion": prediction.model_version,
                       "isProvisional": not bool((prediction.features or {}).get("mq136Calibrated", False)),
                       "inputs": prediction.features,
                       "isDemo": prediction.is_demo},
        "isDemo": bool(reading.is_demo or prediction.is_demo
                       or (sensor_prediction and sensor_prediction.is_demo)
                       or (image and image.is_demo)
                       or (camera_analysis and camera_analysis.is_demo)),
    }


@router.get("/devices/{device_id}/analysis-cycles/latest")
def latest_analysis_cycle(device_id: str, request: Request, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    prediction = db.scalar(select(ModelPrediction).join(
        SensorReading, ModelPrediction.reading_id == SensorReading.id,
    ).where(SensorReading.device_id == device_id,
            ModelPrediction.model_name == "final-water-quality-random-forest",
            ModelPrediction.predicted_class.is_not(None)).order_by(ModelPrediction.created_at.desc()).limit(1))
    if prediction is None:
        raise HTTPException(404, "No complete analysis cycle for device")
    return _analysis_cycle_out(prediction, device_id, db, str(request.base_url))


@router.get("/devices/{device_id}/analysis-cycles/history")
def analysis_cycle_history(device_id: str, request: Request, limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    predictions = db.scalars(select(ModelPrediction).join(
        SensorReading, ModelPrediction.reading_id == SensorReading.id,
    ).where(SensorReading.device_id == device_id,
            ModelPrediction.model_name == "final-water-quality-random-forest",
            ModelPrediction.predicted_class.is_not(None)).order_by(ModelPrediction.created_at.desc()).limit(limit)).all()
    return [_analysis_cycle_out(prediction, device_id, db, str(request.base_url)) for prediction in predictions]


@router.get("/devices/{device_id}/water-quality/current")
def water_quality_current(device_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return _water_quality_rows(device_id, 1, db)


@router.get("/devices/{device_id}/water-quality/history")
def water_quality_history(device_id: str, limit: int = Query(100, ge=1, le=1000), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return _water_quality_rows(device_id, limit, db)


@router.get("/devices/{device_id}/water-quality/{analysis_id}")
def water_quality_by_id(device_id: str, analysis_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    p = db.get(ModelPrediction, analysis_id)
    if p is None or p.model_name != "final-water-quality-random-forest": raise HTTPException(404, "Analysis not found")
    reading = db.get(SensorReading, p.reading_id)
    if reading is None or reading.device_id != device_id: raise HTTPException(404, "Analysis not found")
    return {"id": p.id, "timestamp": p.created_at, "class": p.predicted_class,
            "label": final_label(p.predicted_class), "confidence": p.confidence,
            "probabilities": p.probabilities, "modelVersion": p.model_version,
            "isProvisional": not bool((p.features or {}).get("mq136Calibrated", False)),
            "isDemo": p.is_demo}


@router.get("/water-quality/classes")
def water_quality_classes(_: User = Depends(get_current_user)):
    from ..ml.pipeline import WATER_QUALITY_CLASSES
    return list(WATER_QUALITY_CLASSES.values())


@router.websocket("/realtime")
async def realtime(ws: WebSocket):
    # Dashboard clients may connect with the same JWT used by REST.
    import jwt
    from .. import config
    token = ws.query_params.get("token", "")
    try: jwt.decode(token, config.SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        await ws.close(code=4401); return
    await manager.connect(ws)
    try:
        while True: await ws.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(ws)
