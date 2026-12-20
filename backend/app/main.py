import os
import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from io import BytesIO

from fastapi import APIRouter, FastAPI, Request, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageDraw
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import config
from .database import Base, SessionLocal, engine, get_db
from .models import (SensorReading, SensorMeasurement, GPSPoint, Device, CameraImage,
                     MonitoringNode, CameraAnalysis, CameraDetection, ModelPrediction, WasteDetectionEvent)
from .storage import storage

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("cwprs.api")
from .routers import auth, sensors, system, advanced


def _demo_snapshot() -> bytes:
    """Build an unmistakably synthetic camera fixture for a fresh demo database."""
    image = Image.new("RGB", (960, 540), (8, 42, 61))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 250, 960, 540), fill=(7, 102, 132))
    draw.polygon([(0, 330), (160, 290), (320, 342), (520, 300), (730, 350), (960, 292), (960, 540), (0, 540)], fill=(10, 122, 145))
    draw.line([(0, 330), (160, 290), (320, 342), (520, 300), (730, 350), (960, 292)], fill=(110, 218, 218), width=5)
    draw.rounded_rectangle((38, 36, 560, 126), radius=18, fill=(4, 25, 38))
    draw.text((62, 54), "DEMO SNAPSHOT - SYNTHETIC DATA", fill=(255, 255, 255))
    draw.text((40, 484), "Illustrative only | no live camera or model output", fill=(230, 250, 250))
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def seed_demo_data():
    """Insert a complete, explicitly synthetic dashboard fixture into an empty DB."""
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(SensorReading)):
            return
        base = [
            (7.1, 3.2, 275, 24.8, 0.41),
            (7.2, 3.5, 278, 25.1, 0.44),
            (7.3, 3.8, 281, 25.6, 0.46),
            (7.2, 3.4, 279, 25.4, 0.43),
            (7.1, 3.1, 276, 25.0, 0.42),
            (7.2, 3.3, 280, 25.3, 0.44),
        ]
        now = datetime.now(timezone.utc)
        demo_node = db.scalar(select(MonitoringNode).where(MonitoringNode.node_uid == "demo-device"))
        if demo_node is None:
            demo_node = MonitoringNode(node_uid="demo-device", name="Demo station", latitude=18.5204,
                                       longitude=73.8567, is_active=True)
            db.add(demo_node)
            db.flush()
        if db.get(Device, "demo-device") is None:
            db.add(Device(id="demo-device", monitoring_node_id=demo_node.id, name="Demo device", status="demo"))
        last_reading = None
        for i, (ph, tu, tds, t, mq) in enumerate(base):
            reading = SensorReading(
                timestamp=now - timedelta(hours=len(base) - 1 - i),
                ph=ph, turbidity=tu, tds=tds, temperature=t, mq136=mq,
                dissolved_oxygen=6.8, battery_voltage=4.12, node_id=demo_node.id,
                latitude=18.5204, longitude=73.8567, device_id="demo-device", is_demo=True,
            )
            db.add(reading)
            db.flush()
            last_reading = reading
            demo_classes = {"ph": 2, "turbidity": 1, "tds": 2, "temperature": 2, "mq136": None}
            for key, value in {"ph": ph, "turbidity": tu, "tds": tds, "temperature": t, "mq136": mq}.items():
                db.add(SensorMeasurement(reading_id=reading.id, sensor_key=key, raw_value=value, class_number=demo_classes[key]))
            db.add(SensorMeasurement(reading_id=reading.id, sensor_key="dissolved_oxygen", raw_value=6.8, class_number=None))
            db.add(SensorMeasurement(reading_id=reading.id, sensor_key="battery_voltage", raw_value=4.12, class_number=None))
            db.add(GPSPoint(device_id="demo-device", reading_id=reading.id, latitude=18.5204,
                            longitude=73.8567, timestamp=reading.timestamp))
            db.add(ModelPrediction(reading_id=reading.id, model_name="sensor-random-forest",
                                   model_version="mock-demo-seed-v1", predicted_class=None,
                                   confidence=None, probabilities=None, features=demo_classes, is_demo=True))

        # The demo imagery, detections, and predictions are deliberately synthetic.
        key = "demo-device/demo-snapshot.png"
        snapshot = _demo_snapshot()
        storage.upload(key, snapshot)
        image = CameraImage(filename="demo-snapshot.png", storage_key=key, image_url=storage.get_url(key), device_id="demo-device", node_id=demo_node.id,
                            content_type="image/png", size_bytes=len(snapshot), captured_at=now,
                            latitude=18.5204, longitude=73.8567, reading_id=last_reading.id,
                            processing_status="analyzed", is_demo=True)
        db.add(image)
        db.flush()
        detections = {
            "waterClass": None, "waterConfidence": None,
            "algaeDetected": False, "algaeConfidence": None,
            "plantDetected": False, "plantConfidence": None,
            "microorganismDetected": False, "microorganismConfidence": None,
            "garbageDetected": False, "garbageConfidence": None,
            "plasticDetected": False, "plasticConfidence": None,
        }
        analysis = CameraAnalysis(image_id=image.id, water_class=None, detections=detections,
                                  model_version="mock-demo-seed-v1", is_demo=True)
        db.add(analysis)
        db.flush()
        for kind in ("algae", "plant", "microorganism", "garbage", "plastic"):
            db.add(CameraDetection(analysis_id=analysis.id, detection_type=kind,
                                   detected=detections[f"{kind}Detected"], confidence=None))
        db.add(ModelPrediction(image_id=image.id, reading_id=last_reading.id, model_name="camera-vision",
                               model_version="mock-demo-seed-v1", predicted_class=None, confidence=None,
                               probabilities=None, features=detections, is_demo=True))
        fusion_features = {**{f"{key}Class": value for key, value in demo_classes.items()}, "cameraWaterClass": None}
        db.add(ModelPrediction(image_id=image.id, reading_id=last_reading.id,
                               model_name="final-water-quality-random-forest",
                               model_version="mock-demo-seed-v1", predicted_class=None, confidence=None,
                               probabilities=None, features=fusion_features, is_demo=True))
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    os.makedirs(config.MEDIA_DIR, exist_ok=True)
    if os.getenv("SEED_DEMO_DATA", "1") == "1":
        seed_demo_data()
    yield


app = FastAPI(title="CWPRS Water Quality API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_logging(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("request failed id=%s method=%s path=%s", request_id, request.method, request.url.path)
        raise
    elapsed_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    logger.info("request id=%s method=%s path=%s status=%s elapsed_ms=%.1f", request_id, request.method, request.url.path, response.status_code, elapsed_ms)
    return response

api = APIRouter(prefix="/api")
api.include_router(auth.router)
api.include_router(sensors.router)
api.include_router(advanced.router)
api.include_router(system.router)
app.include_router(api)

os.makedirs(config.MEDIA_DIR, exist_ok=True)
app.mount("/media", StaticFiles(directory=config.MEDIA_DIR), name="media")


@app.get("/api/health", tags=["health"])
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.exception("health check failed")
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ok", "database": "ok"}
