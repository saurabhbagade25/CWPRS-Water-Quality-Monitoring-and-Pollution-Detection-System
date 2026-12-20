import csv
import io
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import report, quality_rules as ml
from ..database import get_db
from ..models import CameraImage, Device, SensorDefinition, SensorMeasurement, SensorReading, User, UserSettings
from ..storage import storage
from ..schemas import CameraLatestOut, SettingsIO
from ..security import get_current_user
from ..ml.pipeline import SENSOR_CONFIG, sensor_label

router = APIRouter(tags=["system"])

CAMERA_ONLINE_WINDOW = timedelta(minutes=5)
DEVICE_ONLINE_WINDOW = timedelta(minutes=5)
EXTRA_SENSOR_META = {
    "dissolved_oxygen": {"label": "Dissolved Oxygen", "unit": "mg/L"},
    "battery_voltage": {"label": "Battery Voltage", "unit": "V"},
}


# ---------------- Camera ----------------
@router.get("/camera/latest", response_model=CameraLatestOut)
def camera_latest(
    request: Request, db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    img = db.scalar(select(CameraImage).order_by(CameraImage.captured_at.desc()).limit(1))
    if img is None:
        return CameraLatestOut(online=False, image_url=None, captured_at=None, is_demo=False)
    captured = img.captured_at
    if captured.tzinfo is None:
        captured = captured.replace(tzinfo=timezone.utc)
    online = datetime.now(timezone.utc) - captured < CAMERA_ONLINE_WINDOW
    return CameraLatestOut(
        online=online,
        image_url=(img.image_url if img.image_url and img.image_url.startswith(("http://", "https://")) else str(request.base_url).rstrip("/") + "/" + (img.image_url.lstrip("/") if img.image_url else "media/" + (img.storage_key or img.filename))),
        captured_at=img.captured_at,
        is_demo=img.is_demo,
    )


@router.get("/system/overview")
def system_overview(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    """Current per-device readings, health, and the exact configured class ranges."""
    now = datetime.now(timezone.utc)
    device_rows = db.scalars(select(Device).order_by(Device.name, Device.id)).all()
    device_by_id = {device.id: device for device in device_rows}
    reading_device_ids = db.scalars(select(SensorReading.device_id).distinct()).all()
    device_ids = sorted(set(device_by_id) | set(reading_device_ids), key=lambda key: (device_by_id[key].name if key in device_by_id else key, key))
    device_summaries = []
    core_keys = list(SENSOR_CONFIG)

    for device_id in device_ids:
        device = device_by_id.get(device_id)
        reading = db.scalar(
            select(SensorReading)
            .where(SensorReading.device_id == device_id)
            .order_by(SensorReading.timestamp.desc(), SensorReading.id.desc())
            .limit(1)
        )
        last_seen = reading.timestamp if reading else None
        if last_seen is not None and last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        is_online = last_seen is not None and now - last_seen <= DEVICE_ONLINE_WINDOW

        configured_rows = db.scalars(
            select(SensorDefinition).where(SensorDefinition.device_id == device_id)
        ).all()
        device_definitions = {row.key: row for row in configured_rows}
        measurements = {}
        if reading is not None:
            measurements = {
                row.sensor_key: row
                for row in db.scalars(
                    select(SensorMeasurement).where(SensorMeasurement.reading_id == reading.id)
                ).all()
            }

        sensors = []
        for key in [*core_keys, *EXTRA_SENSOR_META]:
            default = SENSOR_CONFIG.get(key, EXTRA_SENSOR_META.get(key, {}))
            definition = device_definitions.get(key)
            if key in EXTRA_SENSOR_META:
                value = getattr(reading, key, None) if reading else None
                condition = "Unconfigured" if value is not None else "No reading"
                normal_range = watch_range = None
                rules = []
                source = "No classification ranges"
                label = default["label"]
                unit = default["unit"]
            else:
                value = getattr(reading, key, None) if reading else None
                ranges = ml.THRESHOLDS.get(key)
                condition = ml.sensor_status(key, value) if value is not None and ranges else "Unconfigured" if value is not None else "No reading"
                normal_range = list(ranges["normal"]) if ranges else None
                watch_range = list(ranges["watch"]) if ranges else None
                rules = definition.class_rules if definition else default.get("rules", [])
                source = "Device override" if definition else "Environment default"
                label = definition.label if definition else default.get("label", key)
                unit = definition.unit if definition else default.get("unit", "")

            measurement = measurements.get(key)
            sensors.append({
                "key": key,
                "label": label,
                "unit": unit,
                "value": value,
                "condition": condition,
                "normalRange": normal_range,
                "watchRange": watch_range,
                "classNumber": measurement.class_number if measurement else None,
                "classLabel": sensor_label(key, measurement.class_number) if measurement else None,
                "classRules": rules or [],
                "classificationConfigured": bool(rules),
                "classificationSource": source,
            })

        device_summaries.append({
            "id": device_id,
            "name": device.name if device else device_id,
            "status": "Online" if is_online else "Offline",
            "lastSeen": last_seen,
            "isDemo": bool(reading and reading.is_demo),
            "sensors": sensors,
            "sensorCount": len(sensors),
            "readingsAvailable": sum(sensor["value"] is not None for sensor in sensors),
            "configuredClassSensors": sum(sensor["classificationConfigured"] for sensor in sensors),
        })

    online_count = sum(device["status"] == "Online" for device in device_summaries)
    overall = (
        "Awaiting device" if not device_summaries
        else "Offline" if online_count == 0
        else "Online" if online_count == len(device_summaries)
        else "Degraded"
    )
    return {
        "checkedAt": now,
        "system": {"api": "Online", "database": "Online", "status": overall},
        "deviceCounts": {
            "total": len(device_summaries),
            "online": online_count,
            "offline": len(device_summaries) - online_count,
        },
        "devices": device_summaries,
    }


# ---------------- Settings ----------------
def _get_or_create_settings(db: Session, user: User) -> UserSettings:
    s = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
    if s is None:
        s = UserSettings(user_id=user.id)
        db.add(s)
        db.commit()
        db.refresh(s)
    return s


def _to_out(s: UserSettings) -> SettingsIO:
    return SettingsIO(
        alertThreshold=s.alert_threshold,
        samplingRate=s.sampling_rate,
        emailNotifications=s.email_notifications,
        cameraStreamQuality=s.camera_stream_quality,
        apiEndpoint=s.api_endpoint,
    )


@router.get("/settings", response_model=SettingsIO)
def get_settings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if user.id == 0:
        return SettingsIO()
    return _to_out(_get_or_create_settings(db, user))


@router.put("/settings", response_model=SettingsIO)
def update_settings(
    data: SettingsIO, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    s = _get_or_create_settings(db, user)
    s.alert_threshold = data.alertThreshold
    s.sampling_rate = data.samplingRate
    s.email_notifications = data.emailNotifications
    s.camera_stream_quality = data.cameraStreamQuality
    s.api_endpoint = data.apiEndpoint
    db.commit()
    return _to_out(s)


# ---------------- Reports ----------------
def _readings_for_period(db: Session, hours: int) -> list[SensorReading]:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = db.scalars(
        select(SensorReading)
        .where(SensorReading.timestamp >= since)
        .order_by(SensorReading.timestamp.asc())
        .limit(5000)
    ).all()
    if not rows:
        raise HTTPException(404, "No sensor readings in the selected period")
    return list(rows)


@router.get("/reports/summary")
def report_summary(
    hours: int = Query(24, ge=1, le=720),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Statistics + chart series for the on-screen report preview."""
    return report.compute_summary(_readings_for_period(db, hours), hours)


@router.get("/reports/pdf")
@router.get("/reports/latest.pdf")  # kept for backwards compatibility
def report_pdf(
    hours: int = Query(24, ge=1, le=720),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    summary = report.compute_summary(_readings_for_period(db, hours), hours)
    img = db.scalar(select(CameraImage).order_by(CameraImage.captured_at.desc()).limit(1))
    image_key = (img.storage_key or img.filename) if img else None
    image_path = storage.path(image_key) if image_key and storage.exists(image_key) else None
    pdf = report.build_pdf(summary, user.name, image_path)
    return StreamingResponse(
        io.BytesIO(pdf),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="water-quality-report.pdf"'},
    )


@router.get("/reports/export.csv")
def report_csv(
    hours: int = Query(24, ge=1, le=720),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    rows = _readings_for_period(db, hours)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["timestamp_utc", "ph", "turbidity_ntu", "tds_mg_l", "temperature_c",
                "mq136_v", "latitude", "longitude", "status", "quality_score", "is_demo"])
    for r in rows:
        vals = {k: getattr(r, k) for k in ml.THRESHOLDS}
        a = ml.analyze(vals)
        w.writerow([r.timestamp.isoformat(), r.ph, r.turbidity, r.tds, r.temperature,
                    r.mq136, r.latitude, r.longitude, a.status, a.score, r.is_demo])
    return StreamingResponse(
        io.BytesIO(out.getvalue().encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sensor-readings.csv"'},
    )
