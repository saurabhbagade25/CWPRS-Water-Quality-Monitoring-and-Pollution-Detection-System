from datetime import datetime, timedelta, timezone
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import quality_rules as ml
from ..database import get_db
from ..models import SensorReading, SensorMeasurement, GPSPoint, ModelPrediction, SensorDefinition, Device, CameraImage, LegacyMLPrediction, Alert, User
from ..ml.pipeline import SENSOR_CONFIG, sensor_class, final_label
from ..ml.registry import predict_overall
from ..schemas import (
    AnalysisOut,
    HistoryPoint,
    LatestSensorsOut,
    LocationOut,
    ReadingIn,
    ReadingPatch,
    SensorCardOut,
)
from ..security import get_current_user, require_admin, require_device_key

router = APIRouter(tags=["sensors"])
logger = logging.getLogger("cwprs.ml")

KEYS = ["ph", "turbidity", "tds", "temperature", "mq136"]


def latest_reading(db: Session) -> SensorReading:
    r = db.scalar(select(SensorReading).order_by(SensorReading.timestamp.desc()).limit(1))
    if r is None:
        raise HTTPException(404, "No sensor readings yet")
    return r


def values_of(r: SensorReading) -> dict:
    return {k: getattr(r, k) for k in KEYS}


@router.post("/sensors/readings", status_code=201, dependencies=[Depends(require_device_key)])
def ingest_reading(data: ReadingIn, db: Session = Depends(get_db)):
    """Called by the ESP32 / sensor node. Requires header: X-API-Key"""
    reading = SensorReading(**data.model_dump())
    # SQLAlchemy column defaults are applied at flush time, but this legacy
    # endpoint must know the device before it can load that device's rules.
    reading.device_id = reading.device_id or "demo-device"
    if db.get(Device, reading.device_id) is None:
        db.add(Device(id=reading.device_id, name=reading.device_id, status="online"))
    db.add(reading)
    db.flush()

    configured_rows = db.scalars(
        select(SensorDefinition).where(SensorDefinition.device_id == reading.device_id)
    ).all()
    if not configured_rows:
        device_config = SENSOR_CONFIG
    elif len(configured_rows) != len(KEYS) or {row.key for row in configured_rows} != set(KEYS):
        db.rollback()
        raise HTTPException(409, "Device sensor configuration must contain the five configured sensor keys")
    else:
        device_config = {
            row.key: {"label": row.label, "unit": row.unit, "rules": row.class_rules}
            for row in configured_rows
        }

    vals = values_of(reading)
    classes = {}
    try:
        for key, value in vals.items():
            classes[key] = sensor_class(key, value, device_config) if device_config[key].get("rules") else None
    except (TypeError, ValueError) as exc:
        db.rollback()
        raise HTTPException(409, f"Device sensor class configuration is invalid: {exc}") from exc
    for key, value in vals.items():
        db.add(SensorMeasurement(reading_id=reading.id, sensor_key=key, raw_value=value, class_number=classes.get(key)))
    for key in ("dissolved_oxygen", "battery_voltage"):
        value = getattr(reading, key)
        if value is not None:
            db.add(SensorMeasurement(reading_id=reading.id, sensor_key=key, raw_value=value, class_number=None))
    if reading.latitude is not None and reading.longitude is not None:
        db.add(GPSPoint(device_id=reading.device_id, reading_id=reading.id, latitude=reading.latitude,
                        longitude=reading.longitude, timestamp=reading.timestamp))
    prediction = None
    prediction_details = None
    model_status = "not-trained"
    try:
        inferred = predict_overall(db, reading.device_id, vals, device_config)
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
        logger.exception("Random Forest inference failed for device %s; saving reading without a model result", reading.device_id)
    db.commit()
    return {
        "id": reading.id,
        "modelStatus": model_status,
        "finalModel": ({
            "predictedClass": prediction.predicted_class,
            "predictedLabel": final_label(prediction.predicted_class),
            "confidence": prediction.confidence,
            "probabilities": prediction.probabilities,
            "modelVersion": prediction.model_version,
            "isProvisional": not prediction_details["mq136Calibrated"],
            "isDemo": reading.is_demo,
        } if prediction else None),
    }


@router.get("/sensors/latest", response_model=LatestSensorsOut)
def sensors_latest(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    r = latest_reading(db)
    vals = values_of(r)
    result = ml.analyze(vals)
    definitions = db.scalars(select(SensorDefinition).where(SensorDefinition.device_id == r.device_id)).all()
    configured = {definition.key: definition for definition in definitions}
    cards = [
        SensorCardOut(
            name=configured[k].label if k in configured else SENSOR_CONFIG.get(k, {}).get("label", ml.LABELS[k]),
            value=vals[k],
            unit=configured[k].unit if k in configured else SENSOR_CONFIG.get(k, {}).get("unit", ml.UNITS[k]),
            status=result.sensor_status[k],
        )
        for k in KEYS
    ]
    return LatestSensorsOut(
        timestamp=r.timestamp,
        overall_status=result.status,
        score=result.score,
        sensors=cards,
        is_demo=r.is_demo,
    )


@router.get("/history", response_model=list[HistoryPoint])
def history(
    hours: int = Query(24, ge=1, le=24 * 30),
    limit: int = Query(500, ge=1, le=5000),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = db.scalars(
        select(SensorReading)
        .where(SensorReading.timestamp >= since)
        .order_by(SensorReading.timestamp.desc())
        .limit(limit)
    ).all()
    rows.reverse()  # oldest -> newest for charts
    return [
        HistoryPoint(
            id=r.id,
            device_id=r.device_id,
            time=r.timestamp.strftime("%H:%M"),
            timestamp=r.timestamp,
            **values_of(r),
            latitude=r.latitude,
            longitude=r.longitude,
            is_demo=r.is_demo,
        )
        for r in rows
    ]


@router.patch("/readings/{reading_id}")
def update_reading(
    reading_id: int,
    data: ReadingPatch,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    reading = db.get(SensorReading, reading_id)
    if reading is None:
        raise HTTPException(404, "Reading not found")
    updates = data.model_dump(exclude_unset=True)
    for key, value in updates.items():
        setattr(reading, key, value)
    if (reading.latitude is None) != (reading.longitude is None):
        raise HTTPException(422, "Latitude and longitude must be set or cleared together")

    device_rows = db.scalars(select(SensorDefinition).where(SensorDefinition.device_id == reading.device_id)).all()
    device_config = SENSOR_CONFIG if not device_rows else {
        row.key: {"label": row.label, "unit": row.unit, "rules": row.class_rules}
        for row in device_rows
    }
    classes = {}
    try:
        for key in KEYS:
            value = getattr(reading, key)
            classes[key] = sensor_class(key, value, device_config) if value is not None and device_config.get(key, {}).get("rules") else None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc

    for key in [*KEYS, "dissolved_oxygen", "battery_voltage"]:
        measurement = db.scalar(select(SensorMeasurement).where(
            SensorMeasurement.reading_id == reading.id, SensorMeasurement.sensor_key == key
        ))
        value = getattr(reading, key)
        if value is None:
            if measurement is not None:
                db.delete(measurement)
        elif measurement is None:
            db.add(SensorMeasurement(reading_id=reading.id, sensor_key=key, raw_value=value, class_number=classes.get(key)))
        else:
            measurement.raw_value = value
            measurement.class_number = classes.get(key)

    gps = db.scalar(select(GPSPoint).where(GPSPoint.reading_id == reading.id))
    if reading.latitude is None:
        if gps is not None:
            db.delete(gps)
    elif gps is None:
        db.add(GPSPoint(device_id=reading.device_id, reading_id=reading.id, latitude=reading.latitude,
                        longitude=reading.longitude, timestamp=reading.timestamp))
    else:
        gps.latitude, gps.longitude, gps.timestamp = reading.latitude, reading.longitude, reading.timestamp

    predictions = db.scalars(select(ModelPrediction).where(ModelPrediction.reading_id == reading.id)).all()
    for prediction in predictions:
        if prediction.model_name == "camera-vision" and prediction.image_id is not None:
            prediction.reading_id = None
        else:
            db.delete(prediction)
    for legacy_prediction in db.scalars(select(LegacyMLPrediction).where(LegacyMLPrediction.sensor_reading_id == reading.id)).all():
        db.delete(legacy_prediction)
    db.commit()
    db.refresh(reading)
    return {"id": reading.id, "timestamp": reading.timestamp, "deviceId": reading.device_id,
            "sensors": values_of(reading), "location": {"latitude": reading.latitude, "longitude": reading.longitude}}


@router.delete("/readings/{reading_id}", status_code=204)
def delete_reading(
    reading_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    reading = db.get(SensorReading, reading_id)
    if reading is None:
        raise HTTPException(404, "Reading not found")
    for prediction in db.scalars(select(ModelPrediction).where(ModelPrediction.reading_id == reading.id)).all():
        if prediction.model_name == "camera-vision" and prediction.image_id is not None:
            prediction.reading_id = None
        else:
            db.delete(prediction)
    for row in db.scalars(select(SensorMeasurement).where(SensorMeasurement.reading_id == reading.id)).all():
        db.delete(row)
    for point in db.scalars(select(GPSPoint).where(GPSPoint.reading_id == reading.id)).all():
        db.delete(point)
    for legacy_prediction in db.scalars(select(LegacyMLPrediction).where(LegacyMLPrediction.sensor_reading_id == reading.id)).all():
        db.delete(legacy_prediction)
    for alert in db.scalars(select(Alert).where(Alert.sensor_reading_id == reading.id)).all():
        alert.sensor_reading_id = None
    for image in db.scalars(select(CameraImage).where(CameraImage.reading_id == reading.id)).all():
        image.reading_id = None
    db.delete(reading)
    db.commit()


@router.get("/analysis/latest", response_model=AnalysisOut)
def analysis_latest(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    reading = latest_reading(db)
    a = ml.analyze(values_of(reading))
    return AnalysisOut(
        status=a.status, confidence=a.confidence, issue=a.issue, solution=a.solution,
        is_demo=reading.is_demo,
    )


@router.get("/location/latest", response_model=LocationOut)
def location_latest(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    r = latest_reading(db)
    return LocationOut(latitude=r.latitude, longitude=r.longitude, timestamp=r.timestamp, is_demo=r.is_demo)
